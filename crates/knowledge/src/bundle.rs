//! Portable bounded batches of original signed text capsules.
use super::{Capsule,MAX_CAPSULE,valid_id};
use serde::{Serialize,Deserialize};
use std::{collections::{BTreeMap,BTreeSet},io};
pub const MAX_BUNDLE:usize=1024*1024;
pub const MAX_ENTRIES:usize=128;
fn invalid(msg:&str)->io::Error{io::Error::new(io::ErrorKind::InvalidData,msg)}
#[derive(Serialize,Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bundle{pub format:String,pub capsules:Vec<Capsule>}
#[derive(Serialize)]
pub struct Report{pub documents:usize,pub missing_parents:Vec<String>,pub ancestry_complete:bool}
impl Bundle{
    pub fn parse(data:&[u8])->io::Result<Self>{
        if data.len()>MAX_BUNDLE{return Err(invalid("bundle exceeds 1 MiB"));}
        let b:Self=serde_json::from_slice(data).map_err(io::Error::other)?;
        b.validate()?;Ok(b)
    }
    pub fn validate(&self)->io::Result<Report>{
        if self.format!="nexus-text-bundle-v1"||self.capsules.is_empty()||self.capsules.len()>MAX_ENTRIES{return Err(invalid("invalid bundle format or count"));}
        let mut graph=BTreeMap::new();
        for c in &self.capsules{
            if !c.verify()||serde_json::to_vec(c).map_err(io::Error::other)?.len()>MAX_CAPSULE||graph.insert(c.id.clone(),c.signed.revision.parents.clone()).is_some(){return Err(invalid("invalid or duplicate capsule"));}
        }
        let mut missing=BTreeSet::new();
        for parents in graph.values(){for p in parents{if !valid_id(p){return Err(invalid("invalid parent"));}if !graph.contains_key(p){missing.insert(p.clone());}}}
        let mut known=missing.clone();
        let mut pending=graph;
        while !pending.is_empty(){
            let ready:Vec<_>=pending.iter().filter(|(_,p)|p.iter().all(|id|known.contains(id))).map(|(id,_)|id.clone()).collect();
            if ready.is_empty(){return Err(invalid("cyclic ancestry"));}
            for id in ready{pending.remove(&id);known.insert(id);}
        }
        Ok(Report{documents:self.capsules.len(),ancestry_complete:missing.is_empty(),missing_parents:missing.into_iter().collect()})
    }
    pub fn encode(&self)->io::Result<Vec<u8>>{
        self.validate()?;
        let data=serde_json::to_vec(self).map_err(io::Error::other)?;
        if data.len()>MAX_BUNDLE{return Err(invalid("bundle exceeds 1 MiB; select fewer documents"));}
        Ok(data)
    }
}
#[cfg(test)]
mod tests{
    use super::*;
    use crate::{Revision,SignedRevision};
    use ed25519_dalek::SigningKey;
    fn make(text:&str,parents:Vec<String>)->Capsule{
        let signed=SignedRevision::sign(Revision{title:text.into(),object:blake3::hash(text.as_bytes()).to_hex().to_string(),parents,sources:vec![]},&SigningKey::from_bytes(&[8;32]));
        Capsule{format:"nexus-text-capsule-v1".into(),id:signed.id(),signed,text:text.into()}
    }
    #[test]
    fn full_and_partial_graph_and_tamper(){
        let parent=make("Éducation",vec![]);
        let child=make("Maji",vec![parent.id.clone()]);
        let mut b=Bundle{format:"nexus-text-bundle-v1".into(),capsules:vec![child,parent]};
        assert!(Bundle::parse(&b.encode().unwrap()).unwrap().validate().unwrap().ancestry_complete);
        b.capsules.pop();assert!(!b.validate().unwrap().ancestry_complete);
        b.capsules[0].text.push('!');assert!(b.validate().is_err());
    }
}
