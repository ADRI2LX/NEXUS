//! Signed attachment manifests use a reserved, versioned source marker for v1 compatibility.
use crate::{chunks,get,put,invalid,history::History,knowledge::{Revision,SignedRevision}};
use ed25519_dalek::SigningKey;
use std::{io,path::Path};
pub const MARKER:&str="urn:nexus:attachment:chunks-v1";
pub fn is_attachment(r:&Revision)->bool{r.sources.iter().any(|s|s==MARKER)}
pub fn publish(h:&History,key:&SigningKey,title:String,file:&Path,parents:Vec<String>)->io::Result<String>{
    let object=chunks::store_file(&h.objects,file)?;
    h.append(&SignedRevision::sign(Revision{title,object,parents,sources:vec![MARKER.into()]},key))
}
pub fn validate(h:&History,r:&Revision)->io::Result<()>{
    if is_attachment(r){chunks::verify(&h.objects,&r.object)?;}
    else{get(&h.objects,&r.object)?;}
    Ok(())
}
pub fn copy_dependencies(source:&History,destination:&History,r:&Revision)->io::Result<()>{
    if is_attachment(r){
        chunks::verify(&source.objects,&r.object)?;
        let m=chunks::read_manifest(&source.objects,&r.object)?;
        for chunk in m.chunks{put(&destination.objects,&get(&source.objects,&chunk)?)?;}
    }
    put(&destination.objects,&get(&source.objects,&r.object)?)?;
    Ok(())
}
pub fn extract(h:&History,id:&str,file:&Path)->io::Result<()>{
    let r=h.read(id)?;
    if !is_attachment(&r.revision){return Err(invalid("revision is not a chunked attachment"));}
    chunks::extract(&h.objects,&r.revision.object,file)
}
#[cfg(test)]
mod tests{
    use super::*;
    #[test]
    fn signed_attachment_survives_import_and_rejects_missing_chunk(){
        let t=tempfile::tempdir().unwrap();
        let a=History{objects:t.path().join("a/o"),revisions:t.path().join("a/r")};
        let b=History{objects:t.path().join("b/o"),revisions:t.path().join("b/r")};
        let input=t.path().join("input");
        let bytes=vec![12;chunks::CHUNK_BYTES+9];
        std::fs::write(&input,&bytes).unwrap();
        let id=publish(&a,&SigningKey::from_bytes(&[41;32]),"Attachment".into(),&input,vec![]).unwrap();
        assert_eq!(b.import(&a).unwrap(),1);
        let output=t.path().join("output");
        extract(&b,&id,&output).unwrap();
        assert_eq!(std::fs::read(output).unwrap(),bytes);
        let rev=b.read(&id).unwrap();
        let m=chunks::read_manifest(&b.objects,&rev.revision.object).unwrap();
        std::fs::remove_file(b.objects.join(&m.chunks[0])).unwrap();
        assert!(validate(&b,&rev.revision).is_err());
        assert!(b.import(&a).is_err());
    }
}
