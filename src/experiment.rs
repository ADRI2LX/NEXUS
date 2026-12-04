//! Signed, reproducible integer arithmetic experiments; no factual truth claims.
use crate::{history::History,knowledge::{Revision,SignedRevision},identity::fingerprint,verify,get,put,invalid};
use ed25519_dalek::SigningKey;
use serde::{Serialize,Deserialize};
use std::io;
pub const MARKER:&str="urn:nexus:experiment:arithmetic-v1";
#[derive(Serialize,Deserialize)]
#[serde(deny_unknown_fields)]
struct Experiment{format:String,expression:String,expected:i64}
#[derive(Serialize)]
pub struct Report{
    pub revision:String,pub author:String,pub expression:String,pub expected:i64,
    pub actual:i64,pub matches:bool,pub scope:&'static str,
}
pub fn publish(h:&History,key:&SigningKey,title:&str,expression:&str,expected:i64,parents:Vec<String>)->io::Result<String>{
    if title.trim().is_empty()||title.len()>512||parents.len()>32{return Err(invalid("invalid title or parent count"));}
    if !verify::check(expression,expected)?.matches{return Err(invalid("calculation differs from expected result"));}
    let data=serde_json::to_vec(&Experiment{format:"nexus-arithmetic-v1".into(),expression:expression.into(),expected}).map_err(io::Error::other)?;
    let object=put(&h.objects,&data)?;
    h.append(&SignedRevision::sign(Revision{title:title.into(),object,parents,sources:vec![MARKER.into()]},key))
}
pub fn reproduce(h:&History,id:&str)->io::Result<Report>{
    let signed=h.read(id)?;
    if !signed.revision.sources.iter().any(|s|s==MARKER)||crate::attachments::is_attachment(&signed.revision){return Err(invalid("not an arithmetic experiment"));}
    let data=get(&h.objects,&signed.revision.object)?;
    if data.len()>128*1024{return Err(invalid("experiment too large"));}
    let e:Experiment=serde_json::from_slice(&data).map_err(io::Error::other)?;
    if e.format!="nexus-arithmetic-v1"{return Err(invalid("unknown experiment format"));}
    let check=verify::check(&e.expression,e.expected)?;
    Ok(Report{revision:id.into(),author:fingerprint(&signed.author),expression:e.expression,expected:e.expected,actual:check.actual,matches:check.matches,scope:"signed integer computation only; not verification of real-world premises"})
}
#[cfg(test)]
mod tests{
    use super::*;
    #[test]
    fn signed_reproduction_survives_transfer(){
        let t=tempfile::tempdir().unwrap();
        let a=History{objects:t.path().join("ao"),revisions:t.path().join("ar")};
        let b=History{objects:t.path().join("bo"),revisions:t.path().join("br")};
        let key=SigningKey::from_bytes(&[52;32]);
        let id=publish(&a,&key,"Example","12 3 / 2 +",6,vec![]).unwrap();
        assert!(reproduce(&a,&id).unwrap().matches);
        assert!(publish(&a,&key,"Wrong","12 3 /",5,vec![]).is_err());
        assert_eq!(crate::exchange::transfer(&a,&b,&[id.clone()]).unwrap(),1);
        assert_eq!(reproduce(&b,&id).unwrap().actual,6);
        let bad=serde_json::to_vec(&Experiment{format:"nexus-arithmetic-v1".into(),expression:"1 1 +".into(),expected:3}).unwrap();
        let object=put(&a.objects,&bad).unwrap();
        let wrong=a.append(&SignedRevision::sign(Revision{title:"Incorrect claim".into(),object,parents:vec![],sources:vec![MARKER.into()]},&key)).unwrap();
        assert!(!reproduce(&a,&wrong).unwrap().matches);
    }
}
