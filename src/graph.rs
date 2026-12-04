//! Bounded provenance graph of a signed revision and its ancestors.
use crate::{history::History,identity::fingerprint,attachments,invalid};
use serde::Serialize;
use std::{collections::{BTreeMap,BTreeSet},io};
const LIMIT:usize=512;
#[derive(Serialize)]
pub struct Node { pub id:String,pub title:String,pub author:String,pub sources:Vec<String> }
#[derive(Serialize)]
pub struct Edge { pub child:String,pub parent:String }
#[derive(Serialize)]
pub struct Graph { pub root:String,pub nodes:Vec<Node>,pub edges:Vec<Edge>,pub shared_sources:BTreeMap<String,Vec<String>> }
pub fn trace(h:&History,root:&str)->io::Result<Graph>{
    let mut pending=vec![root.to_owned()];
    let mut visited=BTreeSet::new();
    let mut nodes=Vec::new();
    let mut edges=Vec::new();
    let mut sources:BTreeMap<String,BTreeSet<String>>=BTreeMap::new();
    while let Some(id)=pending.pop(){
        if visited.contains(&id){continue;}
        if visited.len()>=LIMIT{return Err(invalid("provenance graph exceeds 512 revisions"));}
        visited.insert(id.clone());
        let r=h.read(&id)?;
        let refs:Vec<_>=r.revision.sources.into_iter().filter(|s|s!=attachments::MARKER).collect();
        for source in &refs{sources.entry(source.clone()).or_default().insert(id.clone());}
        for parent in r.revision.parents{
            edges.push(Edge{child:id.clone(),parent:parent.clone()});
            pending.push(parent);
        }
        nodes.push(Node{id,title:r.revision.title,author:fingerprint(&r.author),sources:refs});
    }
    nodes.sort_by(|a,b|a.id.cmp(&b.id));
    edges.sort_by(|a,b|(&a.child,&a.parent).cmp(&(&b.child,&b.parent)));
    let shared_sources=sources.into_iter().filter(|(_,ids)|ids.len()>1).map(|(s,ids)|(s,ids.into_iter().collect())).collect();
    Ok(Graph{root:root.into(),nodes,edges,shared_sources})
}
#[cfg(test)]
mod tests{
    use super::*;
    use crate::{put,knowledge::{Revision,SignedRevision}};
    use ed25519_dalek::SigningKey;
    #[test]
    fn graph_preserves_shared_citation(){
        let t=tempfile::tempdir().unwrap();
        let h=History{objects:t.path().join("o"),revisions:t.path().join("r")};
        let object=put(&h.objects,b"lesson").unwrap();
        let key=SigningKey::from_bytes(&[9;32]);
        let add=|title:&str,parents|h.append(&SignedRevision::sign(Revision{title:title.into(),object:object.clone(),parents,sources:vec!["urn:source:test".into()]},&key)).unwrap();
        let p=add("Parent",vec![]);
        let c=add("Child",vec![p]);
        let g=trace(&h,&c).unwrap();
        assert_eq!(g.nodes.len(),2);
        assert_eq!(g.edges.len(),1);
        assert_eq!(g.shared_sources["urn:source:test"].len(),2);
    }
}
