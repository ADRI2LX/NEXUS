//! Selective parent-closed history exchange for offline and local peers.
use crate::{history::History,attachments,invalid};
use std::{collections::{BTreeMap,BTreeSet,VecDeque},io};
use serde::Serialize;
const LIMIT:usize=4096;
#[derive(Serialize)]
pub struct Plan{pub requested:Vec<String>,pub ordered:Vec<String>,pub already_present:usize}
pub fn plan(source:&History,dest:&History,heads:&[String])->io::Result<Plan>{
    if heads.is_empty()||heads.len()>128{return Err(invalid("select 1–128 revisions"));}
    let mut pending:VecDeque<_>=heads.iter().cloned().collect();
    let mut seen=BTreeSet::new();
    let mut revisions=BTreeMap::new();
    let mut present=0;
    while let Some(id)=pending.pop_front(){
        if !seen.insert(id.clone()){continue;}
        if seen.len()>LIMIT{return Err(invalid("exchange exceeds 4096 revisions"));}
        let r=source.read(&id)?;
        attachments::validate(source,&r.revision)?;
        if std::fs::symlink_metadata(dest.revisions.join(&id)).is_ok(){
            let local=dest.read(&id)?;
            attachments::validate(dest,&local.revision)?;
            present+=1;
        }
        pending.extend(r.revision.parents.iter().cloned());
        revisions.insert(id,r);
    }
    let mut ordered=Vec::new();
    let mut known=BTreeSet::new();
    while !revisions.is_empty(){
        let ready:Vec<_>=revisions.iter().filter(|(_,r)|r.revision.parents.iter().all(|p|known.contains(p))).map(|(id,_)|id.clone()).collect();
        if ready.is_empty(){return Err(invalid("invalid ancestry"));}
        for id in ready{
            revisions.remove(&id);
            known.insert(id.clone());
            ordered.push(id);
        }
    }
    Ok(Plan{requested:heads.to_vec(),ordered,already_present:present})
}
pub fn transfer(source:&History,dest:&History,heads:&[String])->io::Result<usize>{
    let plan=plan(source,dest,heads)?;
    let mut copied=0;
    for id in plan.ordered{
        if std::fs::symlink_metadata(dest.revisions.join(&id)).is_ok(){continue;}
        let r=source.read(&id)?;
        attachments::copy_dependencies(source,dest,&r.revision)?;
        dest.append(&r)?;
        copied+=1;
    }
    Ok(copied)
}
#[cfg(test)]
mod tests{
    use super::*;
    use crate::{put,knowledge::{Revision,SignedRevision}};
    use ed25519_dalek::SigningKey;
    #[test]
    fn copies_only_selected_branch_and_ancestors(){
        let t=tempfile::tempdir().unwrap();
        let h=History{objects:t.path().join("so"),revisions:t.path().join("sr")};
        let d=History{objects:t.path().join("do"),revisions:t.path().join("dr")};
        let key=SigningKey::from_bytes(&[8;32]);
        let add=|title:&str,parents:Vec<String>|{
            let object=put(&h.objects,title.as_bytes()).unwrap();
            h.append(&SignedRevision::sign(Revision{title:title.into(),object,parents,sources:vec![]},&key)).unwrap()
        };
        let root=add("root",vec![]);
        let child=add("selected",vec![root.clone()]);
        let other=add("private",vec![root.clone()]);
        assert_eq!(plan(&h,&d,&[child.clone()]).unwrap().ordered,vec![root.clone(),child.clone()]);
        assert_eq!(transfer(&h,&d,&[child.clone()]).unwrap(),2);
        assert_eq!(transfer(&h,&d,&[child.clone()]).unwrap(),0);
        assert!(d.read(&other).is_err());
        assert!(d.read(&child).is_ok());
        assert!(plan(&h,&d,&["f".repeat(64)]).is_err());
    }
}
