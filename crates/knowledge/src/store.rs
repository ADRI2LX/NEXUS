//! Bounded local immutable capsule library. Paths are supplied by trusted native callers.
use super::{inspect_capsule,valid_id,CapsuleView,MAX_CAPSULE};
use std::{fs,io::{self,Read,Write},path::{Path,PathBuf}};
use serde::Serialize;
use unicode_normalization::{UnicodeNormalization,char::is_combining_mark};
use std::collections::{BTreeMap,BTreeSet};
const MAX_DOCS:usize=128;
fn invalid(msg:&str)->io::Error{io::Error::new(io::ErrorKind::InvalidData,msg)}
#[derive(Serialize)]
pub struct Entry{pub id:String,pub title:String,pub author:String}
pub struct Store{root:PathBuf}
#[derive(Serialize)]
pub struct Match{pub id:String,pub title:String,pub author:String,pub score:usize}
#[derive(Serialize)]
pub struct VectorMatch{pub id:String,pub title:String,pub author:String,pub score:f64}
#[derive(Serialize)]
pub struct Evidence{pub id:String,pub title:String,pub author:String,pub excerpt:String,pub byte_offset:usize,pub matched_terms:usize}
#[derive(Serialize)]
pub struct Ancestry{pub id:String,pub verified_revisions:usize,pub missing_parents:Vec<String>,pub ancestry_complete:bool}
pub(crate) fn tokens(s:&str)->BTreeSet<String>{
    let normalized:String=s.nfkd().filter(|c|!is_combining_mark(*c)).flat_map(char::to_lowercase).collect();
    normalized.split(|c:char|!c.is_alphanumeric()).filter(|s|!s.is_empty()).map(str::to_owned).collect()
}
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
    /// Bounded full-text retrieval over verified local text; no model or network needed.
    pub fn search(&self,query:&str)->io::Result<Vec<Match>>{
        if query.len()>800{return Err(invalid("query too long"));}
        let terms=tokens(query);if terms.is_empty()||terms.len()>32{return Err(invalid("invalid query"));}
        let mut hits=Vec::new();
        for id in self.ids()?{
            let d=self.read(&id)?;
            let title=tokens(&d.title);let body=tokens(&d.text);
            if !terms.iter().all(|t|title.contains(t)||body.contains(t)){continue;}
            let score=terms.intersection(&title).count()*3+terms.intersection(&body).count();
            hits.push(Match{id:d.id,title:d.title,author:d.author,score});
        }
        hits.sort_by(|a,b|b.score.cmp(&a.score).then(a.title.cmp(&b.title)).then(a.id.cmp(&b.id)));
        Ok(hits)
    }
    /// Local binary TF-IDF cosine similarity, not neural embeddings.
    pub fn search_vector(&self,query:&str)->io::Result<Vec<VectorMatch>>{
        if query.len()>800{return Err(invalid("query too long"));}
        let terms=tokens(query);
        if terms.is_empty()||terms.len()>32{return Err(invalid("invalid query"));}
        let mut corpus=Vec::new();let mut frequencies:BTreeMap<String,usize>=BTreeMap::new();
        for id in self.ids()?{
            let d=self.read(&id)?;
            let mut words=tokens(&d.text);words.extend(tokens(&d.title));
            for term in &words{*frequencies.entry(term.clone()).or_default()+=1;}
            if frequencies.len()>200000{return Err(invalid("vector vocabulary limit"));}
            corpus.push((Entry{id:d.id,title:d.title,author:d.author},words));
        }
        let count=corpus.len() as f64;
        let weight=|term:&str|{let df=frequencies.get(term).copied().unwrap_or(0) as f64;((count+1.0)/(df+1.0)).ln()+1.0};
        let qnorm=terms.iter().map(|w|weight(w).powi(2)).sum::<f64>().sqrt();
        let mut hits=Vec::new();
        for (d,words) in corpus{
            let dot=terms.intersection(&words).map(|w|weight(w).powi(2)).sum::<f64>();
            if dot==0.0{continue;}
            let norm=words.iter().map(|w|weight(w).powi(2)).sum::<f64>().sqrt();
            hits.push(VectorMatch{id:d.id,title:d.title,author:d.author,score:(dot/(norm*qnorm)).min(1.0)});
        }
        hits.sort_by(|a,b|b.score.total_cmp(&a.score).then(a.id.cmp(&b.id)));hits.truncate(20);Ok(hits)
    }
    /// Extract exact signed passages, without generating claims. All query terms
    /// need not occur in a single passage; the count is reported explicitly.
    pub fn evidence(&self,query:&str)->io::Result<Vec<Evidence>>{
        if query.len()>800{return Err(invalid("query too long"));}
        let terms=tokens(query);if terms.is_empty()||terms.len()>32{return Err(invalid("invalid query"));}
        let mut results=Vec::new();
        for id in self.ids()?{
            let doc=self.read(&id)?;
            let mut start=0usize;let mut best=None;
            // Unicode-safe windows up to 400 characters, 80-character overlap.
            let mut offsets:Vec<_>=doc.text.char_indices().map(|(i,_)|i).collect();offsets.push(doc.text.len());
            while start+1<offsets.len(){
                let end=(start+400).min(offsets.len()-1);
                let excerpt=&doc.text[offsets[start]..offsets[end]];
                let count=tokens(excerpt).intersection(&terms).count();
                if count>0&&best.as_ref().map_or(true,|(n,_,_):&(usize,usize,String)|count>*n){best=Some((count,offsets[start],excerpt.to_owned()));}
                if end==offsets.len()-1{break;}start+=320;
            }
            if let Some((matched_terms,byte_offset,excerpt))=best{results.push(Evidence{id:doc.id,title:doc.title,author:doc.author,excerpt,byte_offset,matched_terms});}
        }
        results.sort_by(|a,b|b.matched_terms.cmp(&a.matched_terms).then(a.id.cmp(&b.id)));results.truncate(8);Ok(results)
    }
    /// Verify all locally available ancestors; absence is distinct from corruption.
    pub fn ancestry(&self,id:&str)->io::Result<Ancestry>{
        let available:BTreeSet<_>=self.ids()?.into_iter().collect();
        if !available.contains(id){return Err(invalid("unknown revision"));}
        let mut pending=vec![id.to_owned()];let mut graph=BTreeMap::new();let mut missing=BTreeSet::new();
        while let Some(next)=pending.pop(){
            if graph.contains_key(&next)||missing.contains(&next){continue;}
            if !available.contains(&next){missing.insert(next);continue;}
            let d=self.read(&next)?;
            pending.extend(d.parents.iter().cloned());graph.insert(next,d.parents);
        }
        let count=graph.len();
        let mut known=missing.clone();
        while !graph.is_empty(){
            let ready:Vec<_>=graph.iter().filter(|(_,p)|p.iter().all(|id|known.contains(id))).map(|(id,_)|id.clone()).collect();
            if ready.is_empty(){return Err(invalid("cyclic ancestry"));}
            for id in ready{graph.remove(&id);known.insert(id);}
        }
        Ok(Ancestry{id:id.into(),verified_revisions:count,ancestry_complete:missing.is_empty(),missing_parents:missing.into_iter().collect()})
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
        self.encode_selection(ids)
    }
    /// Export only the explicitly selected revision and all of its verified ancestors.
    pub fn export_branch(&self,id:&str)->io::Result<Vec<u8>>{
        if !self.ancestry(id)?.ancestry_complete{return Err(invalid("complete local ancestry required"));}
        let mut seen=BTreeSet::new();let mut pending=vec![id.to_owned()];
        while let Some(next)=pending.pop(){
            if !seen.insert(next.clone()){continue;}
            if seen.len()>super::bundle::MAX_ENTRIES{return Err(invalid("branch exceeds bundle count"));}
            pending.extend(self.read(&next)?.parents);
        }
        self.encode_selection(seen.into_iter().collect())
    }
    fn encode_selection(&self,ids:Vec<String>)->io::Result<Vec<u8>>{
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
    fn search_and_local_ancestry(){
        let t=tempfile::tempdir().unwrap();let store=Store::open(t.path()).unwrap();
        let parent=store.import(&capsule("Éducation")).unwrap();
        let key=SigningKey::from_bytes(&[3;32]);let text="L’eau et les sciences";
        let child=SignedRevision::sign(Revision{title:"Cours".into(),object:blake3::hash(text.as_bytes()).to_hex().to_string(),parents:vec![parent.clone()],sources:vec![]},&key);
        let id=child.id();let data=serde_json::to_vec(&crate::Capsule{format:"nexus-text-capsule-v1".into(),id:id.clone(),signed:child,text:text.into()}).unwrap();
        store.import(&data).unwrap();
        assert_eq!(store.search("education").unwrap()[0].id,parent);
        let evidence=store.evidence("EAU sciences").unwrap();assert_eq!(evidence[0].id,id);assert_eq!(evidence[0].excerpt,text);assert_eq!(evidence[0].byte_offset,0);assert_eq!(evidence[0].matched_terms,2);
        assert!(store.evidence("notpresent").unwrap().is_empty());
        assert_eq!(store.search("EAU sciences").unwrap()[0].id,id);
        assert!(store.search("absent").unwrap().is_empty());
        assert!(store.ancestry(&id).unwrap().ancestry_complete);
        let unrelated=store.import(&capsule("private unrelated text")).unwrap();
        let ranked=store.search_vector("eau absent").unwrap();
        assert_eq!(ranked.len(),1);assert_eq!(ranked[0].id,id);assert!(ranked[0].score>0.0&&ranked[0].score<1.0);
        assert!(store.search_vector("nothingmatching").unwrap().is_empty());
        let bytes=store.export_branch(&id).unwrap();
        let batch=crate::bundle::Bundle::parse(&bytes).unwrap();
        assert!(batch.validate().unwrap().ancestry_complete);
        let ids:BTreeSet<_>=batch.capsules.iter().map(|c|c.id.clone()).collect();
        assert_eq!(ids,BTreeSet::from([parent.clone(),id.clone()]));assert!(!ids.contains(&unrelated));
        let destination=tempfile::tempdir().unwrap();let dest=Store::open(destination.path()).unwrap();
        dest.import_bundle(&bytes).unwrap();assert!(dest.ancestry(&id).unwrap().ancestry_complete);
        fs::remove_file(t.path().join(format!("{parent}.json"))).unwrap();
        let report=store.ancestry(&id).unwrap();assert!(!report.ancestry_complete);assert_eq!(report.missing_parents,vec![parent]);assert!(store.export_branch(&id).is_err());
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
