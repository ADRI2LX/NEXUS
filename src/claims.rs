//! Verifiable literal quotations from local signed documents.
use crate::{get,invalid,history::History,identity::fingerprint,trust::{TrustStore,Status}};
use serde::Serialize;
use std::io;
#[derive(Debug,Serialize)]
pub struct QuoteReport{
    pub source_revision:String,
    pub source_author:String,
    pub author_status:Status,
    pub exact_match:bool,
    pub byte_offset:Option<usize>,
    pub context:Option<String>,
    pub verdict:&'static str,
}
pub fn verify_quote(h:&History,id:&str,quote:&str,policy:&TrustStore)->io::Result<QuoteReport>{
    if quote.trim().is_empty()||quote.len()>8192{return Err(invalid("quotation must contain 1–8192 bytes"));}
    let r=h.read(id)?;
    if crate::attachments::is_attachment(&r.revision){return Err(invalid("binary attachment quotation extraction is not supported"));}
    let bytes=get(&h.objects,&r.revision.object)?;
    let body=std::str::from_utf8(&bytes).map_err(io::Error::other)?;
    let offset=body.find(quote);
    let context=offset.map(|start|{
        let mut a=start.saturating_sub(160);
        let mut b=(start+quote.len()+160).min(body.len());
        while !body.is_char_boundary(a){a+=1;}
        while !body.is_char_boundary(b){b-=1;}
        body[a..b].to_owned()
    });
    Ok(QuoteReport{source_revision:id.into(),source_author:fingerprint(&r.author),author_status:policy.status(&r.author),exact_match:offset.is_some(),byte_offset:offset,context,
        verdict:if offset.is_some(){"literal quotation found; factual truth not established"}else{"literal quotation not found; paraphrase not assessed"}})
}
#[cfg(test)]
mod tests{
    use super::*;
    use crate::{put,knowledge::{Revision,SignedRevision}};
    use ed25519_dalek::SigningKey;
    #[test]
    fn finds_exact_text_and_detects_altered_quote(){
        let t=tempfile::tempdir().unwrap();
        let h=History{objects:t.path().join("o"),revisions:t.path().join("r")};
        let object=put(&h.objects,"Échantillon : 24 élèves, estimation.".as_bytes()).unwrap();
        let id=h.append(&SignedRevision::sign(Revision{title:"Survey".into(),object,parents:vec![],sources:vec![]},&SigningKey::from_bytes(&[31;32]))).unwrap();
        let trust=TrustStore::default();
        let report=verify_quote(&h,&id,"24 élèves",&trust).unwrap();
        assert!(report.exact_match);
        assert!(report.context.unwrap().contains("estimation"));
        assert!(!verify_quote(&h,&id,"42 élèves",&trust).unwrap().exact_match);
    }
}
