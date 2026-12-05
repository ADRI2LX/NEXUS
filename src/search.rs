//! Bounded token-aware lexical retrieval over signed revision content.
use crate::{history::History,get,list,invalid,attachments};
use serde::Serialize;
use std::{io,collections::BTreeSet};
use unicode_normalization::{UnicodeNormalization,char::is_combining_mark};

#[derive(Debug,Serialize)]
pub struct Hit{pub id:String,pub title:String,pub score:usize,pub excerpt:String,pub excerpt_byte_offset:Option<usize>,pub author_fingerprint:String}
fn normalize(text:&str)->String{
    text.nfd().filter(|c|!is_combining_mark(*c)).flat_map(char::to_lowercase).collect()
}
fn tokens(text:&str)->BTreeSet<String>{
    normalize(text).split(|c:char|!c.is_alphanumeric()).filter(|s|!s.is_empty()).map(str::to_owned).collect()
}
fn stop(s:&str)->bool{
    matches!(s,"the"|"a"|"an"|"is"|"of"|"in"|"and"|"to"|"what"|"how"|"le"|"la"|"les"|"un"|"une"|"des"|"de"|"du"|"et"|"est"|"que"|"quoi"|"comment"|"pour"|"dans"|"en")
}
pub(crate) fn query_terms(query:&str)->io::Result<BTreeSet<String>>{
    if query.len()>4096{return Err(invalid("query exceeds limit"));}
    let all=tokens(query);
    if all.len()>64{return Err(invalid("too many query terms"));}
    let filtered:BTreeSet<_>=all.iter().filter(|s|!stop(s)).cloned().collect();
    Ok(if filtered.is_empty(){all}else{filtered})
}
fn score(terms:&BTreeSet<String>,field:&BTreeSet<String>)->usize{
    terms.intersection(field).count()
}
fn excerpt(body:&str,terms:&BTreeSet<String>)->(String,Option<usize>){
    let words:Vec<&str>=body.split_whitespace().collect();
    if words.is_empty(){return (String::new(),None);}
    let position=words.iter().position(|word|score(terms,&tokens(word))>0).unwrap_or(0);
    let start=position.saturating_sub(8);
    let end=(position+35).min(words.len());
    // All slices originate from body; preserve original whitespace and UTF-8.
    let a=words[start].as_ptr() as usize-body.as_ptr() as usize;
    let b=words[end-1].as_ptr() as usize-body.as_ptr() as usize+words[end-1].len();
    (body[a..b].chars().take(240).collect(),Some(a))
}
pub(crate) fn rank(id:String,r:crate::knowledge::SignedRevision,bytes:&[u8],terms:&BTreeSet<String>)->Option<Hit>{
        let body:String=if attachments::is_attachment(&r.revision){String::new()}else{std::str::from_utf8(bytes).unwrap_or("").chars().take(200_000).collect()};
        let title=tokens(&r.revision.title);
        let text=tokens(&body);
        let sources=tokens(&r.revision.sources.iter().filter(|s|s.as_str()!=attachments::MARKER).cloned().collect::<Vec<_>>().join(" "));
        let title_hits=score(&terms,&title);
        let text_hits=score(&terms,&text);
        let source_hits=score(&terms,&sources);
        let coverage=terms.iter().filter(|t|title.contains(*t)||text.contains(*t)||sources.contains(*t)).count();
        let score=4*title_hits+2*text_hits+source_hits+3*coverage;
        if score>0{
            let (excerpt,excerpt_byte_offset)=excerpt(&body,&terms);
            return Some(Hit{id,title:r.revision.title,score,excerpt,excerpt_byte_offset,author_fingerprint:crate::identity::fingerprint(&r.author)});
        }
        None
}
pub fn search(h:&History,query:&str,limit:usize)->io::Result<Vec<Hit>>{
    let terms=query_terms(query)?;
    if terms.is_empty()||limit==0{return Ok(vec![]);}
    let mut hits=Vec::new();
    for id in list(&h.revisions)?{
        let r=h.read(&id)?;
        let bytes=get(&h.objects,&r.revision.object)?;
        if let Some(hit)=rank(id,r,&bytes,&terms){hits.push(hit);}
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
    fn excerpt_preserves_original_whitespace_and_unicode(){
        let body="Intro\n\tÉducation   et eau.";
        let (quote,offset)=excerpt(body,&tokens("education"));
        assert_eq!(quote,body);
        assert_eq!(offset,Some(0));
        assert_eq!(excerpt("   ",&tokens("water")),(String::new(),None));
    }
    #[test]
    fn finds_signed_text(){
        let t=tempfile::tempdir().unwrap();
        let h=History{objects:t.path().join("objects"),revisions:t.path().join("revisions")};
        let body=format!("{} Éducation et water.","intro ".repeat(100));
        let object=put(&h.objects,body.as_bytes()).unwrap();
        let id=h.append(&SignedRevision::sign(Revision{title:"Science".into(),object,parents:vec![],sources:vec![]},&SigningKey::from_bytes(&[7;32]))).unwrap();
        let hits=search(&h,"What is education?",10).unwrap();
        assert_eq!(hits[0].id,id);
        assert!(hits[0].excerpt.contains("Éducation"));
        let offset=hits[0].excerpt_byte_offset.unwrap();
        assert_eq!(&body[offset..offset+hits[0].excerpt.len()],hits[0].excerpt);
        assert!(search(&h,"water",10).is_ok());
        assert!(search(&h,"cat",10).unwrap().is_empty());
        assert!(search(&h,"unknown",10).unwrap().is_empty());
    }
}
