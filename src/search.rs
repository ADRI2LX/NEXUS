//! Deterministic lexical search over signed revision titles, sources and UTF-8 content.
use crate::{history::History,get,list};
use serde::Serialize;
use std::io;
#[derive(Debug,Serialize)]
pub struct Hit {pub id:String,pub title:String,pub score:usize,pub excerpt:String}
pub fn search(h:&History,query:&str,limit:usize)->io::Result<Vec<Hit>>{
    let terms:Vec<String>=query.split_whitespace().map(str::to_lowercase).collect();
    if terms.is_empty(){return Ok(vec![]);}
    let mut hits=Vec::new();
    for id in list(&h.revisions)?{
        let r=h.read(&id)?;
        let bytes=get(&h.objects,&r.revision.object)?;
        let body=std::str::from_utf8(&bytes).unwrap_or("");
        let title=r.revision.title.to_lowercase();
        let text=body.to_lowercase();
        let sources=r.revision.sources.join(" ").to_lowercase();
        let score:usize=terms.iter().map(|t|4*usize::from(title.contains(t.as_str()))+2*usize::from(text.contains(t.as_str()))+usize::from(sources.contains(t.as_str()))).sum();
        if score>0 {
            let excerpt=body.lines().find(|line|terms.iter().any(|t|line.to_lowercase().contains(t.as_str()))).unwrap_or(body).chars().take(240).collect();
            hits.push(Hit{id,title:r.revision.title,score,excerpt});
        }
    }
    hits.sort_by(|a,b|b.score.cmp(&a.score).then(a.id.cmp(&b.id)));
    hits.truncate(limit.min(100));
    Ok(hits)
}
#[cfg(test)]
mod tests{
    use super::*;
    use crate::{put,knowledge::{Revision,SignedRevision}};
    use ed25519_dalek::SigningKey;
    #[test]
    fn finds_signed_text(){
        let t=tempfile::tempdir().unwrap();
        let h=History{objects:t.path().join("objects"),revisions:t.path().join("revisions")};
        let object=put(&h.objects,b"Water is essential").unwrap();
        let id=h.append(&SignedRevision::sign(Revision{title:"Science".into(),object,parents:vec![],sources:vec![]},&SigningKey::from_bytes(&[7;32]))).unwrap();
        assert_eq!(search(&h,"water",10).unwrap()[0].id,id);
        assert!(search(&h,"unknown",10).unwrap().is_empty());
    }
}
