//! Explicit interchange of unsigned mobile drafts with the signed engine.
use crate::{attachments, history::History, invalid, get, put, knowledge::{Revision,SignedRevision}};
use ed25519_dalek::SigningKey;
use serde::{Deserialize,Serialize};
use std::{collections::BTreeSet,fs,io::{self,Read,Write},path::Path};
const FORMAT:&str="nexus-drafts-v1";
const MAX_BYTES:usize=4*1024*1024;
const MAX_DRAFTS:usize=1000;
#[derive(Clone,Serialize,Deserialize,PartialEq,Eq,PartialOrd,Ord)]
#[serde(deny_unknown_fields)]
struct Entry{title:String,body:String}
#[derive(Serialize,Deserialize)]
#[serde(deny_unknown_fields)]
struct Backup{format:String,drafts:Vec<Entry>}
#[derive(Serialize)]
pub struct Preview{pub title:String,pub text_bytes:usize}
#[derive(Serialize)]
pub struct ImportReport{pub imported:usize,pub already_present:usize,pub revision_ids:Vec<String>}
fn validate(mut e:Entry)->io::Result<Entry>{
    if e.title.encode_utf16().count()>200||e.body.encode_utf16().count()>32768||e.title.contains('\0')||e.body.contains('\0')||e.title.trim().is_empty()||e.body.trim().is_empty(){return Err(invalid("invalid mobile draft"));}
    e.title=e.title.trim().to_owned();Ok(e)
}
fn load(path:&Path)->io::Result<Vec<Entry>>{
    if !fs::symlink_metadata(path)?.is_file(){return Err(invalid("not a regular backup file"));}
    let mut data=Vec::new();
    fs::File::open(path)?.take(MAX_BYTES as u64+1).read_to_end(&mut data)?;
    if data.len()>MAX_BYTES{return Err(invalid("mobile backup exceeds 4 MiB"));}
    let backup:Backup=serde_json::from_slice(&data).map_err(io::Error::other)?;
    if backup.format!=FORMAT||backup.drafts.len()>MAX_DRAFTS{return Err(invalid("invalid mobile backup format or count"));}
    let mut seen=BTreeSet::new();let mut result=Vec::new();
    for entry in backup.drafts{let e=validate(entry)?;if seen.insert(e.clone()){result.push(e);}}
    Ok(result)
}
pub fn preview(path:&Path)->io::Result<Vec<Preview>>{
    Ok(load(path)?.into_iter().map(|e|Preview{title:e.title,text_bytes:e.body.len()}).collect())
}
pub fn import(h:&History,key:&SigningKey,path:&Path)->io::Result<ImportReport>{
    // Validate all draft content before performing any writes. I/O failures may leave partial imports.
    let entries=load(path)?;
    let mut report=ImportReport{imported:0,already_present:0,revision_ids:vec![]};
    for e in entries{
        let object=put(&h.objects,e.body.as_bytes())?;
        let signed=SignedRevision::sign(Revision{title:e.title,object,parents:vec![],sources:vec!["urn:nexus:mobile-draft-import-v1".into()]},key);
        let id=signed.id();
        if fs::symlink_metadata(h.revisions.join(&id)).is_ok(){
            let existing=h.read(&id)?;attachments::validate(h,&existing.revision)?;report.already_present+=1;
        }else{h.append(&signed)?;report.imported+=1;}
        report.revision_ids.push(id);
    }
    Ok(report)
}
pub fn export(h:&History,ids:&[String],target:&Path)->io::Result<usize>{
    if ids.is_empty()||ids.len()>MAX_DRAFTS{return Err(invalid("select 1–1000 text revisions"));}
    let mut seen=BTreeSet::new();let mut drafts=Vec::new();let mut total=0;
    for id in ids{
        let signed=h.read(id)?;
        if attachments::is_attachment(&signed.revision)||signed.revision.sources.iter().any(|s|s.starts_with("urn:nexus:")&&s!="urn:nexus:mobile-draft-import-v1"){return Err(invalid("only ordinary text revisions can be exported as drafts"));}
        let bytes=get(&h.objects,&signed.revision.object)?;
        let body=String::from_utf8(bytes).map_err(io::Error::other)?;
        let entry=validate(Entry{title:signed.revision.title,body})?;
        total+=entry.title.len()+entry.body.len();
        if total>MAX_BYTES{return Err(invalid("mobile backup exceeds limit"));}
        if seen.insert(entry.clone()){drafts.push(entry);}
    }
    let count=drafts.len();
    let data=serde_json::to_vec(&Backup{format:FORMAT.into(),drafts}).map_err(io::Error::other)?;
    if data.len()>MAX_BYTES{return Err(invalid("mobile backup exceeds 4 MiB"));}
    let parent=target.parent().filter(|p|!p.as_os_str().is_empty()).unwrap_or(Path::new("."));
    let mut file=tempfile::NamedTempFile::new_in(parent)?;
    file.write_all(&data)?;file.as_file().sync_all()?;file.persist_noclobber(target).map_err(|e|e.error)?;
    Ok(count)
}
#[cfg(test)]
mod tests{
    use super::*;
    #[test]
    fn shared_fixture(){
        let t=tempfile::tempdir().unwrap();
        let path=t.path().join("mobile.json");
        fs::write(&path,include_str!("../examples/mobile-drafts.json")).unwrap();
        let rows=load(&path).unwrap();
        assert_eq!(rows.len(),2);
        assert_eq!(rows[0].title,"Éducation");
        assert!(rows[0].body.contains("水"));
    }
    #[test]
    fn mobile_roundtrip_and_validation(){
        let temp=tempfile::tempdir().unwrap();let root=temp.path();
        let h=History{objects:root.join("o"),revisions:root.join("r")};
        let key=SigningKey::from_bytes(&[24;32]);
        let input=root.join("input.json");
        fs::write(&input,r#"{"format":"nexus-drafts-v1","drafts":[{"title":"Éducation","body":"Maji"},{"title":"Éducation","body":"Maji"}]}"#).unwrap();
        assert_eq!(preview(&input).unwrap().len(),1);
        let report=import(&h,&key,&input).unwrap();assert_eq!(report.imported,1);
        assert_eq!(import(&h,&key,&input).unwrap().already_present,1);
        let out=root.join("output.json");assert_eq!(export(&h,&report.revision_ids,&out).unwrap(),1);
        assert_eq!(load(&input).unwrap()[0].body,load(&out).unwrap()[0].body);
        assert!(export(&h,&report.revision_ids,&out).is_err());
        fs::write(&input,r#"{"format":"nexus-drafts-v1","drafts":[{"title":"Valid","body":"OK"},{"title":"","body":"invalid"}]}"#).unwrap();
        assert!(import(&h,&key,&input).is_err());
        assert_eq!(crate::list(&h.revisions).unwrap().len(),1);
    }
}
