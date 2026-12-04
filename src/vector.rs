//! Offline sparse TF-IDF cosine retrieval. Lexical vector baseline, not neural embeddings.
use crate::{history::History,list,get,attachments,invalid};
use serde::Serialize;
use std::{collections::{BTreeMap,BTreeSet},io};
use unicode_normalization::{UnicodeNormalization,char::is_combining_mark};
const MAX_DOCS:usize=2048;
const MAX_TOKENS:usize=4096;
const MAX_CHARS:usize=100_000;
#[derive(Debug,Serialize)]
pub struct Hit{pub id:String,pub title:String,pub similarity:f64,pub excerpt:String}
fn terms(text:&str)->Vec<String>{
    let normalized:String=text.nfd().filter(|c|!is_combining_mark(*c)).flat_map(char::to_lowercase).collect();
    normalized.split(|c:char|!c.is_alphanumeric()).filter(|s|!s.is_empty()&&!matches!(*s,"the"|"a"|"an"|"is"|"of"|"and"|"what"|"how"|"in"|"to"|"le"|"la"|"les"|"de"|"du"|"des"|"et"|"est"|"que"|"comment"|"un"|"une"|"en"|"dans")).take(MAX_TOKENS).map(str::to_owned).collect()
}
fn counts(text:&str)->BTreeMap<String,f64>{
    let mut result=BTreeMap::new();
    for t in terms(text){*result.entry(t).or_insert(0.0)+=1.0;}
    result
}
fn weight(c:f64,df:usize,n:usize)->f64{(1.0+c.ln())*(1.0+((1.0+n as f64)/(1.0+df as f64)).ln())}
pub fn search(h:&History,query:&str,limit:usize)->io::Result<Vec<Hit>>{
    if query.len()>4096{return Err(invalid("query exceeds limit"));}
    let q=counts(query);
    if q.is_empty()||limit==0{return Ok(vec![]);}
    let ids=list(&h.revisions)?;
    if ids.len()>MAX_DOCS{return Err(invalid("vector scan limited to 2048 revisions; use indexed search"));}
    let mut docs=Vec::new();
    let mut df:BTreeMap<String,usize>=BTreeMap::new();
    for id in ids{
        let r=h.read(&id)?;
        let bytes=get(&h.objects,&r.revision.object)?;
        let body:String=if attachments::is_attachment(&r.revision){String::new()}else{std::str::from_utf8(&bytes).unwrap_or("").chars().take(MAX_CHARS).collect()};
        let mut c=counts(&body);
        for (t,n) in counts(&r.revision.title){*c.entry(t).or_insert(0.0)+=2.0*n;}
        for t in c.keys(){*df.entry(t.clone()).or_insert(0)+=1;}
        let matches:BTreeSet<_>=q.keys().cloned().collect();
        let mut preview=String::new();
        let words:Vec<_>=body.split_whitespace().collect();
        if !words.is_empty(){
            let i=words.iter().position(|w|terms(w).iter().any(|t|matches.contains(t))).unwrap_or(0);
            preview=words[i.saturating_sub(8)..(i+30).min(words.len())].join(" ").chars().take(240).collect();
        }
        docs.push((id,r.revision.title,c,preview));
    }
    let n=docs.len();
    let qnorm=q.iter().map(|(t,c)|weight(*c,*df.get(t).unwrap_or(&0),n).powi(2)).sum::<f64>().sqrt();
    let mut hits=Vec::new();
    for (id,title,c,excerpt) in docs{
        let norm=c.iter().map(|(t,v)|weight(*v,df[t],n).powi(2)).sum::<f64>().sqrt();
        if norm==0.0{continue;}
        let dot=q.iter().filter_map(|(t,v)|c.get(t).map(|d|weight(*v,df[t],n)*weight(*d,df[t],n))).sum::<f64>();
        let similarity=(dot/(norm*qnorm)).clamp(0.0,1.0);
        if similarity>0.0{hits.push(Hit{id,title,similarity,excerpt});}
    }
    hits.sort_by(|a,b|b.similarity.total_cmp(&a.similarity).then(a.id.cmp(&b.id)));
    hits.truncate(limit.min(100));
    Ok(hits)
}
#[cfg(test)]
mod tests{
    use super::*;
    use crate::{put,knowledge::{Revision,SignedRevision}};
    use ed25519_dalek::SigningKey;
    #[test]
    fn ranking_and_accent_folding(){
        let t=tempfile::tempdir().unwrap();
        let h=History{objects:t.path().join("o"),revisions:t.path().join("r")};
        let key=SigningKey::from_bytes(&[6;32]);
        let add=|title:&str,body:&str|{
            let object=put(&h.objects,body.as_bytes()).unwrap();
            h.append(&SignedRevision::sign(Revision{title:title.into(),object,parents:vec![],sources:vec![]},&key)).unwrap()
        };
        let relevant=add("Éducation","Éducation science");
        add("Cuisine","riz tomate eau");
        let hits=search(&h,"Comment education science?",10).unwrap();
        assert_eq!(hits[0].id,relevant);
        assert_eq!(hits.len(),1);
        assert!(hits[0].similarity<=1.0);
        assert!(search(&h,"unknown",10).unwrap().is_empty());
    }
}
