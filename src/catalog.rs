//! Rebuildable SQLite FTS5 index. Search results are derived, not authoritative.
use crate::{get,list,history::History,invalid};
use rusqlite::{Connection,params};
use serde::Serialize;
use std::{io,path::Path};
fn db_err(e:rusqlite::Error)->io::Error{io::Error::other(e.to_string())}
const MAX_BODY_CHARS:usize=200_000;
#[derive(Debug,Serialize)]
pub struct IndexedHit{pub id:String,pub title:String,pub excerpt:String,pub rank:f64}
fn open(path:&Path)->io::Result<Connection>{
    let db=Connection::open(path).map_err(db_err)?;
    db.execute_batch("PRAGMA trusted_schema=OFF; CREATE VIRTUAL TABLE IF NOT EXISTS knowledge USING fts5(id UNINDEXED,title,body,sources,tokenize='unicode61 remove_diacritics 2');").map_err(db_err)?;
    Ok(db)
}
pub fn rebuild(h:&History,path:&Path)->io::Result<usize>{
    let mut db=open(path)?;
    let tx=db.transaction().map_err(db_err)?;
    tx.execute("DELETE FROM knowledge",[]).map_err(db_err)?;
    let ids=list(&h.revisions)?;
    for id in &ids{
        let r=h.read(id)?;
        let bytes=get(&h.objects,&r.revision.object)?;
        let body:String=if crate::attachments::is_attachment(&r.revision){String::new()}else{std::str::from_utf8(&bytes).unwrap_or("").chars().take(MAX_BODY_CHARS).collect()};
        tx.execute("INSERT INTO knowledge(id,title,body,sources) VALUES (?1,?2,?3,?4)",params![id,r.revision.title,body,r.revision.sources.join(" ")]).map_err(db_err)?;
    }
    tx.commit().map_err(db_err)?;
    Ok(ids.len())
}
pub fn search(path:&Path,query:&str,limit:usize)->io::Result<Vec<IndexedHit>>{
    if query.len()>4096{return Err(invalid("query too long"));}
    let terms:Vec<String>=query.split_whitespace().take(32).map(|t|format!("\"{}\"",t.replace('"',"\"\""))).collect();
    if terms.is_empty(){return Ok(vec![]);}
    let db=Connection::open_with_flags(path,rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY).map_err(db_err)?;
    let mut statement=db.prepare("SELECT id,title,snippet(knowledge,2,'[',']','…',20),bm25(knowledge,0.0,4.0,1.0,0.5) FROM knowledge WHERE knowledge MATCH ?1 ORDER BY 4,id LIMIT ?2").map_err(db_err)?;
    let rows=statement.query_map(params![terms.join(" OR "),limit.min(100) as i64],|r|Ok(IndexedHit{id:r.get(0)?,title:r.get(1)?,excerpt:r.get(2)?,rank:r.get(3)?})).map_err(db_err)?;
    rows.collect::<Result<Vec<_>,_>>().map_err(db_err)
}
#[cfg(test)]
mod tests{
    use super::*;
    use crate::{put,knowledge::{Revision,SignedRevision}};
    use ed25519_dalek::SigningKey;
    #[test]
    fn index_search_and_rebuild(){
        let t=tempfile::tempdir().unwrap();
        let h=History{objects:t.path().join("objects"),revisions:t.path().join("revisions")};
        let object=put(&h.objects,"Éducation et sciences".as_bytes()).unwrap();
        let id=h.append(&SignedRevision::sign(Revision{title:"Lesson".into(),object,parents:vec![],sources:vec![]},&SigningKey::from_bytes(&[4;32]))).unwrap();
        let path=t.path().join("index.sqlite");
        assert_eq!(rebuild(&h,&path).unwrap(),1);
        assert_eq!(search(&path,"education",10).unwrap()[0].id,id);
        assert_eq!(rebuild(&h,&path).unwrap(),1);
        assert_eq!(search(&path,"education",10).unwrap().len(),1);
        assert!(search(&path,"missing",10).unwrap().is_empty());
    }
}
