//! Causal multi-value registers over signed revision DAGs.
//! Each field keeps concurrent writes until a later revision observes and resolves them.
use crate::{get,put,invalid,history::History,knowledge::{Revision,SignedRevision}};
use ed25519_dalek::SigningKey;
use serde::{Serialize,Deserialize};
use std::{collections::{BTreeMap,BTreeSet},io};
const MAX_REVISIONS:usize=512;
const MAX_PATCH_BYTES:usize=1024*1024;
#[derive(Debug,Serialize,Deserialize)]
pub struct Patch{
    pub format:String,
    pub fields:BTreeMap<String,Option<String>>,
}
impl Patch{
    pub fn new(fields:BTreeMap<String,Option<String>>)->Self{Self{format:"nexus-metadata-v1".into(),fields}}
    fn validate(&self)->io::Result<()>{
        if self.format!="nexus-metadata-v1" || self.fields.len()>256 ||
           self.fields.iter().any(|(k,v)|k.is_empty()||k.len()>128||v.as_ref().is_some_and(|v|v.len()>16384)){
            return Err(invalid("invalid metadata patch"));
        }
        Ok(())
    }
}
#[derive(Debug,Serialize,PartialEq,Eq)]
pub struct Value{pub revision:String,pub value:Option<String>}
pub fn publish(h:&History,key:&SigningKey,title:String,parents:Vec<String>,patch:Patch)->io::Result<String>{
    patch.validate()?;
    if !parents.is_empty(){ materialize(h,&parents)?; }
    let bytes=serde_json::to_vec(&patch).map_err(io::Error::other)?;
    if bytes.len()>MAX_PATCH_BYTES{return Err(invalid("patch too large"));}
    let object=put(&h.objects,&bytes)?;
    h.append(&SignedRevision::sign(Revision{title,object,parents,sources:vec![]},key))
}
pub fn materialize(h:&History,heads:&[String])->io::Result<BTreeMap<String,Vec<Value>>>{
    let mut nodes=BTreeMap::new();
    let mut todo=heads.to_vec();
    while let Some(id)=todo.pop(){
        if nodes.contains_key(&id){continue;}
        if nodes.len()>=MAX_REVISIONS{return Err(invalid("metadata history exceeds limit"));}
        let r=h.read(&id)?;
        let bytes=get(&h.objects,&r.revision.object)?;
        if bytes.len()>MAX_PATCH_BYTES{return Err(invalid("patch too large"));}
        let patch:Patch=serde_json::from_slice(&bytes).map_err(io::Error::other)?;
        patch.validate()?;
        todo.extend(r.revision.parents.iter().cloned());
        nodes.insert(id,(r.revision.parents,patch.fields));
    }
    // Topological order; union of ancestor IDs yields causal dominance.
    let mut ancestry:BTreeMap<String,BTreeSet<String>>=BTreeMap::new();
    let mut state:BTreeMap<String,Vec<Value>>=BTreeMap::new();
    while ancestry.len()<nodes.len(){
        let ready:Vec<_>=nodes.iter().filter(|(id,(parents,_))|!ancestry.contains_key(*id)&&parents.iter().all(|p|ancestry.contains_key(p))).map(|(id,_)|id.clone()).collect();
        if ready.is_empty(){return Err(invalid("invalid metadata ancestry"));}
        for id in ready{
            let (parents,fields)=&nodes[&id];
            let mut observed=BTreeSet::new();
            for p in parents{
                observed.insert(p.clone());
                observed.extend(ancestry[p].iter().cloned());
            }
            for (field,value) in fields{
                let versions=state.entry(field.clone()).or_default();
                versions.retain(|v|!observed.contains(&v.revision));
                versions.push(Value{revision:id.clone(),value:value.clone()});
            }
            ancestry.insert(id,observed);
        }
    }
    for versions in state.values_mut(){versions.sort_by(|a,b|a.revision.cmp(&b.revision));}
    Ok(state)
}
#[cfg(test)]
mod tests{
    use super::*;
    #[test]
    fn concurrent_edits_converge_and_resolution_observes_both(){
        let t=tempfile::tempdir().unwrap();
        let h=History{objects:t.path().join("objects"),revisions:t.path().join("revisions")};
        let key=SigningKey::from_bytes(&[19;32]);
        let write=|parents,fields|publish(&h,&key,"Metadata".into(),parents,Patch::new(fields)).unwrap();
        let root=write(vec![],BTreeMap::from([("title".into(),Some("Original".into()))]));
        let a=write(vec![root.clone()],BTreeMap::from([("title".into(),Some("A".into())),("language".into(),Some("fr".into()))]));
        let b=write(vec![root],BTreeMap::from([("title".into(),Some("B".into())),("topic".into(),Some("science".into()))]));
        let merged=materialize(&h,&[a.clone(),b.clone()]).unwrap();
        assert_eq!(merged,materialize(&h,&[b.clone(),a.clone(),a.clone()]).unwrap());
        assert_eq!(merged["title"].len(),2);
        assert_eq!(merged["language"].len(),1);
        assert_eq!(merged["topic"].len(),1);
        let c=write(vec![a,b],BTreeMap::from([("title".into(),Some("Resolved".into())),("topic".into(),None)]));
        let resolved=materialize(&h,&[c]).unwrap();
        assert_eq!(resolved["title"][0].value.as_deref(),Some("Resolved"));
        assert_eq!(resolved["topic"][0].value,None);
    }
}
