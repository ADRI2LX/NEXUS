//! Bounded local immutable capsule library. Paths are supplied by trusted native callers.
use super::{inspect_capsule,valid_id,CapsuleView,MAX_CAPSULE};
use std::{fs,io::{self,Read,Write},path::{Path,PathBuf}};
use serde::Serialize;
const MAX_DOCS:usize=128;
fn invalid(msg:&str)->io::Error{io::Error::new(io::ErrorKind::InvalidData,msg)}
#[derive(Serialize)]
pub struct Entry{pub id:String,pub title:String,pub author:String}
pub struct Store{root:PathBuf}
fn read(path:&Path)->io::Result<Vec<u8>>{
    let m=fs::symlink_metadata(path)?;
    if !m.is_file()||m.len()>MAX_CAPSULE as u64{return Err(invalid("invalid capsule file"));}
    let mut data=Vec::new();fs::File::open(path)?.take(MAX_CAPSULE as u64+1).read_to_end(&mut data)?;
    if data.len()>MAX_CAPSULE{return Err(invalid("capsule too large"));}Ok(data)
}
impl Store{
    pub fn open(root:&Path)->io::Result<Self>{
        fs::create_dir_all(root)?;
        if !fs::symlink_metadata(root)?.is_dir(){return Err(invalid("invalid library directory"));}
        Ok(Self{root:root.to_path_buf()})
    }
    fn ids(&self)->io::Result<Vec<String>>{
        let mut ids=Vec::new();
        for entry in fs::read_dir(&self.root)?{
            let e=entry?;let name=e.file_name();let name=name.to_str().ok_or_else(||invalid("invalid filename"))?;
            if let Some(id)=name.strip_suffix(".json"){
                if !valid_id(id)||!e.file_type()?.is_file(){return Err(invalid("unexpected capsule file"));}
                ids.push(id.to_owned());if ids.len()>MAX_DOCS{return Err(invalid("library limit"));}
            }
        }
        ids.sort();Ok(ids)
    }
    pub fn read(&self,id:&str)->io::Result<CapsuleView>{
        if !valid_id(id){return Err(invalid("invalid id"));}
        let doc=inspect_capsule(&read(&self.root.join(format!("{id}.json")))?).ok_or_else(||invalid("invalid signature or text"))?;
        if doc.id!=id{return Err(invalid("filename mismatch"));}Ok(doc)
    }
    pub fn list(&self)->io::Result<Vec<Entry>>{
        let mut result=Vec::new();
        for id in self.ids()?{let d=self.read(&id)?;result.push(Entry{id:d.id,title:d.title,author:d.author});}
        result.sort_by(|a,b|a.title.cmp(&b.title).then(a.id.cmp(&b.id)));Ok(result)
    }
    pub fn import(&self,data:&[u8])->io::Result<String>{
        let d=inspect_capsule(data).ok_or_else(||invalid("invalid capsule"))?;
        let path=self.root.join(format!("{}.json",d.id));
        match fs::symlink_metadata(&path){
            Ok(_)=>{self.read(&d.id)?;return Ok(d.id)},
            Err(e) if e.kind()==io::ErrorKind::NotFound=>{},
            Err(e)=>return Err(e)
        }
        // Native UI serializes calls; a single process owns this app-private library.
        if self.ids()?.len()>=MAX_DOCS{return Err(invalid("library full"));}
        let mut temp=tempfile::NamedTempFile::new_in(&self.root)?;
        temp.write_all(data)?;temp.as_file().sync_all()?;
        match temp.persist_noclobber(&path){
            Ok(_)=>{},
            Err(e) if e.error.kind()==io::ErrorKind::AlreadyExists=>{self.read(&d.id)?;},
            Err(e)=>return Err(e.error)
        }
        Ok(d.id)
    }
    pub fn export_bundle(&self,selected:Option<&str>)->io::Result<Vec<u8>>{
        let ids=match selected{Some(id)=>{self.read(id)?;vec![id.to_owned()]},None=>self.ids()?};
        let mut capsules=Vec::new();let mut total=0;
        for id in ids{
            let data=read(&self.root.join(format!("{id}.json")))?;
            let c:super::Capsule=serde_json::from_slice(&data).map_err(io::Error::other)?;
            if c.id!=id||!c.verify(){return Err(invalid("invalid capsule"));}
            total+=data.len();if total>super::bundle::MAX_BUNDLE{return Err(invalid("select fewer documents"));}
            capsules.push(c);
        }
        super::bundle::Bundle{format:"nexus-text-bundle-v1".into(),capsules}.encode()
    }
    pub fn import_bundle(&self,data:&[u8])->io::Result<super::bundle::Report>{
        let b=super::bundle::Bundle::parse(data)?;
        let report=b.validate()?;
        let existing=self.ids()?.into_iter().collect::<std::collections::BTreeSet<_>>();
        let new=b.capsules.iter().filter(|c|!existing.contains(&c.id)).count();
        if existing.len()+new>MAX_DOCS{return Err(invalid("library full"));}
        // Validate existing duplicates before any write. I/O errors may leave partial progress.
        for c in &b.capsules{if existing.contains(&c.id){self.read(&c.id)?;}}
        for c in &b.capsules{self.import(&serde_json::to_vec(c).map_err(io::Error::other)?)?;}
        Ok(report)
    }
    /// Keep the legacy file until the user explicitly removes it. Repeated migration is harmless.
    pub fn migrate(&self,legacy:&Path)->io::Result<()>{
        match fs::symlink_metadata(legacy){
            Ok(_)=>{self.import(&read(legacy)?)?;Ok(())},
            Err(e) if e.kind()==io::ErrorKind::NotFound=>Ok(()),
            Err(e)=>Err(e)
        }
    }
}
#[cfg(test)]
mod tests{
    use super::*;
    use crate::{Capsule,Revision,SignedRevision};
    use ed25519_dalek::SigningKey;
    fn capsule(text:&str)->Vec<u8>{
        let signed=SignedRevision::sign(Revision{title:text.into(),object:blake3::hash(text.as_bytes()).to_hex().to_string(),parents:vec![],sources:vec![]},&SigningKey::from_bytes(&[3;32]));
        serde_json::to_vec(&Capsule{format:"nexus-text-capsule-v1".into(),id:signed.id(),signed,text:text.into()}).unwrap()
    }
    #[test]
    fn migration_multiple_dedup_reopen_and_tamper(){
        let t=tempfile::tempdir().unwrap();let root=t.path().join("signed");let legacy=t.path().join("signed-text.json");
        fs::write(&legacy,capsule("Éducation")).unwrap();
        let store=Store::open(&root).unwrap();store.migrate(&legacy).unwrap();store.migrate(&legacy).unwrap();
        let second=store.import(&capsule("Maji")).unwrap();assert_eq!(store.import(&capsule("Maji")).unwrap(),second);
        let batch=store.export_bundle(None).unwrap();
        let other=Store::open(&t.path().join("other")).unwrap();
        assert_eq!(other.import_bundle(&batch).unwrap().documents,2);
        other.import_bundle(&batch).unwrap();assert_eq!(other.list().unwrap().len(),2);
        assert!(other.import_bundle(b"invalid").is_err());assert_eq!(other.list().unwrap().len(),2);
        assert!(legacy.exists());assert_eq!(Store::open(&root).unwrap().list().unwrap().len(),2);
        assert_eq!(store.read(&second).unwrap().text,"Maji");assert!(store.read("../secret").is_err());
        assert!(store.import(b"invalid").is_err());assert_eq!(store.list().unwrap().len(),2);
        fs::write(root.join(format!("{second}.json")),b"tampered").unwrap();
        assert!(store.read(&second).is_err());assert!(store.list().is_err());assert!(store.import(&capsule("Maji")).is_err());
    }
}
