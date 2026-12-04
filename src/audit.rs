//! Audit a trusted local store without silently skipping invalid revisions.
use crate::{get,valid_id,history::History};
use serde::Serialize;
use std::{fs,io,collections::BTreeSet};
#[derive(Default,Serialize)]
pub struct Audit{pub objects:usize,pub revisions:usize,pub orphan_objects:usize,pub issues:Vec<String>}
pub fn inspect(h:&History)->io::Result<Audit>{
    let mut report=Audit::default();
    let mut objects=BTreeSet::new();
    let mut referenced=BTreeSet::new();
    for entry in fs::read_dir(&h.objects)?{
        let id=entry?.file_name().to_string_lossy().into_owned();
        if !valid_id(&id){continue;}
        objects.insert(id.clone());
        report.objects+=1;
        if let Err(e)=get(&h.objects,&id){report.issues.push(format!("object {id}: {e}"));}
    }
    for entry in fs::read_dir(&h.revisions)?{
        let id=entry?.file_name().to_string_lossy().into_owned();
        if !valid_id(&id){continue;}
        report.revisions+=1;
        match h.read(&id){
            Ok(r)=>{
                referenced.insert(r.revision.object.clone());
                if let Err(e)=crate::attachments::validate(h,&r.revision){report.issues.push(format!("revision {id} object: {e}"));}
                if crate::attachments::is_attachment(&r.revision){
                    if let Ok(m)=crate::chunks::read_manifest(&h.objects,&r.revision.object){referenced.extend(m.chunks);}
                }
                for parent in r.revision.parents{
                    if let Err(e)=h.read(&parent){report.issues.push(format!("revision {id} parent {parent}: {e}"));}
                }
            },
            Err(e)=>report.issues.push(format!("revision {id}: {e}")),
        }
    }
    report.orphan_objects=objects.difference(&referenced).count();
    report.issues.sort();
    Ok(report)
}
#[cfg(test)]
mod tests{
    use super::*;
    #[test]
    fn reports_corruption(){
        let t=tempfile::tempdir().unwrap();
        let h=History{objects:t.path().join("o"),revisions:t.path().join("r")};
        fs::create_dir_all(&h.revisions).unwrap();
        let id=crate::put(&h.objects,b"sample").unwrap();
        fs::write(h.objects.join(id),b"corruption").unwrap();
        assert_eq!(inspect(&h).unwrap().issues.len(),1);
    }
}
