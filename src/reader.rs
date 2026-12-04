//! Safe plain-text document reader for signed revisions.
use crate::{get,history::History,attachments,identity::fingerprint};
use serde::Serialize;
use std::io;
const MAX_TEXT:usize=100_000;
#[derive(Serialize)]
pub struct Document{
    pub id:String,
    pub title:String,
    pub author:String,
    pub sources:Vec<String>,
    pub parents:Vec<String>,
    pub kind:&'static str,
    pub text:Option<String>,
    pub truncated:bool,
    pub bytes:u64,
}
pub fn read(h:&History,id:&str)->io::Result<Document>{
    let r=h.read(id)?;
    let (kind,text,truncated,bytes)=if attachments::is_attachment(&r.revision){
        let manifest=crate::chunks::read_manifest(&h.objects,&r.revision.object)?;
        attachments::validate(h,&r.revision)?;
        ("attachment",None,false,manifest.length)
    }else{
        let bytes=get(&h.objects,&r.revision.object)?;
        match std::str::from_utf8(&bytes){
            Ok(text)=>{
                let preview:String=text.chars().take(MAX_TEXT).collect();
                let truncated=preview.len()<text.len();
                ("text",Some(preview),truncated,bytes.len() as u64)
            },
            Err(_)=>("binary",None,false,bytes.len() as u64),
        }
    };
    Ok(Document{id:id.into(),title:r.revision.title,author:fingerprint(&r.author),sources:r.revision.sources.into_iter().filter(|s|s!=attachments::MARKER).collect(),parents:r.revision.parents,kind,text,truncated,bytes})
}
