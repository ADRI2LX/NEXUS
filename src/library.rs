//! Bounded local library browsing. A summary verifies the revision envelope, not every attachment chunk.
use crate::{history::History,identity::fingerprint,attachments,list,invalid};
use serde::Serialize;
use std::io;
#[derive(Serialize)]
pub struct Entry{pub id:String,pub title:String,pub author:String,pub parents:usize,pub sources:usize,pub attachment:bool}
#[derive(Serialize)]
pub struct Page{pub total:usize,pub offset:usize,pub entries:Vec<Entry>}
pub fn browse(h:&History,offset:usize,limit:usize)->io::Result<Page>{
    if limit==0||limit>100{return Err(invalid("page size must be 1..100"));}
    let ids=list(&h.revisions)?;
    let total=ids.len();
    let mut entries=Vec::new();
    for id in ids.into_iter().skip(offset).take(limit){
        let r=h.read(&id)?;
        let attachment=attachments::is_attachment(&r.revision);
        entries.push(Entry{id,title:r.revision.title,author:fingerprint(&r.author),parents:r.revision.parents.len(),sources:r.revision.sources.iter().filter(|s|s.as_str()!=attachments::MARKER).count(),attachment});
    }
    Ok(Page{total,offset,entries})
}
#[cfg(test)]
mod tests{
    use super::*;
    use crate::{put,knowledge::{Revision,SignedRevision}};
    use ed25519_dalek::SigningKey;
    #[test]
    fn paging(){
        let t=tempfile::tempdir().unwrap();
        let h=History{objects:t.path().join("o"),revisions:t.path().join("r")};
        let object=put(&h.objects,b"lesson").unwrap();
        for title in ["A","B","C"]{
            h.append(&SignedRevision::sign(Revision{title:title.into(),object:object.clone(),parents:vec![],sources:vec![]},&SigningKey::from_bytes(&[22;32]))).unwrap();
        }
        let a=browse(&h,0,2).unwrap();
        let b=browse(&h,2,2).unwrap();
        assert_eq!(a.total,3);
        assert_eq!(a.entries.len(),2);
        assert_eq!(b.entries.len(),1);
        assert_ne!(a.entries[0].id,b.entries[0].id);
        assert!(browse(&h,0,101).is_err());
    }
}
