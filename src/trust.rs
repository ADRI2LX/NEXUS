//! Local user-managed trust policy. Trust is not evidence of factual accuracy.
use crate::{identity::fingerprint,valid_id,invalid};
use serde::{Serialize,Deserialize};
use std::{collections::BTreeMap,fs,io,path::Path};
#[derive(Debug,Clone,Copy,PartialEq,Eq,Serialize,Deserialize)]
#[serde(rename_all="snake_case")]
pub enum Status { Trusted, Blocked, Unknown }
#[derive(Default,Serialize,Deserialize)]
pub struct TrustStore { authors:BTreeMap<String,Status> }
impl TrustStore{
    pub fn load(path:&Path)->io::Result<Self>{
        match fs::read(path){
            Ok(data)=>serde_json::from_slice(&data).map_err(io::Error::other),
            Err(e) if e.kind()==io::ErrorKind::NotFound=>Ok(Self::default()),
            Err(e)=>Err(e),
        }
    }
    pub fn set(&mut self,id:&str,status:Status)->io::Result<()>{
        if !valid_id(id){return Err(invalid("invalid author fingerprint"));}
        if status==Status::Unknown{self.authors.remove(id);}else{self.authors.insert(id.to_owned(),status);}
        Ok(())
    }
    pub fn status(&self,public:&[u8;32])->Status{
        self.authors.get(&fingerprint(public)).copied().unwrap_or(Status::Unknown)
    }
    pub fn save(&self,path:&Path)->io::Result<()>{
        let parent=path.parent().filter(|p|!p.as_os_str().is_empty()).unwrap_or(Path::new("."));
        let mut tmp=tempfile::NamedTempFile::new_in(parent)?;
        serde_json::to_writer_pretty(&mut tmp,self).map_err(io::Error::other)?;
        tmp.as_file().sync_all()?;
        tmp.persist(path).map_err(|e|e.error)?;
        Ok(())
    }
}
#[cfg(test)]
mod tests{
    use super::*;
    #[test]
    fn policy_roundtrip(){
        let t=tempfile::tempdir().unwrap();
        let p=t.path().join("trust.json");
        let key=[8;32];
        let mut trust=TrustStore::load(&p).unwrap();
        assert_eq!(trust.status(&key),Status::Unknown);
        trust.set(&fingerprint(&key),Status::Trusted).unwrap();
        trust.save(&p).unwrap();
        let mut trust=TrustStore::load(&p).unwrap();
        assert_eq!(trust.status(&key),Status::Trusted);
        trust.set(&fingerprint(&key),Status::Blocked).unwrap();
        assert_eq!(trust.status(&key),Status::Blocked);
    }
}
