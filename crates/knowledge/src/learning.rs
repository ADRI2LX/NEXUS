//! Small supervised, ephemeral local candidate. Explicit human labels are not attested.
use crate::store::{Store,tokens};
use serde::{Deserialize,Serialize};
use std::{collections::{BTreeMap,BTreeSet},io};
fn invalid(s:&str)->io::Error{io::Error::new(io::ErrorKind::InvalidData,s)}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Example{pub id:String,pub label:String}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Plan{pub train:Vec<Example>,pub test:Vec<Example>,pub query:String}
#[derive(Serialize)]
pub struct Prediction{pub id:String,pub actual:String,pub predicted:Option<String>}
#[derive(Serialize)]
pub struct Report{
    pub algorithm:&'static str,pub train_rows:usize,pub test_rows:usize,pub vocabulary:usize,
    pub accuracy:f64,pub balanced_accuracy:f64,pub majority_baseline:f64,
    pub predictions:Vec<Prediction>,pub candidate_meets_minimum:bool,pub suggestion:Option<String>,
    pub activated:bool
}
struct Class{docs:usize,counts:BTreeMap<String,usize>}
fn predict(words:&BTreeSet<String>,classes:&BTreeMap<String,Class>,vocab:&BTreeSet<String>,n:usize)->Option<String>{
    let matched:Vec<_>=words.intersection(vocab).collect();if matched.is_empty(){return None;}
    let mut scores=Vec::new();
    for (label,c) in classes{
        let total:usize=c.counts.values().sum();
        let mut score=(c.docs as f64/n as f64).ln();
        for term in &matched{score+=((c.counts.get(*term).copied().unwrap_or(0)+1) as f64/(total+vocab.len()) as f64).ln();}
        scores.push((score,label));
    }
    scores.sort_by(|a,b|b.0.total_cmp(&a.0).then(a.1.cmp(b.1)));
    if scores.len()<2||(scores[0].0-scores[1].0).abs()<1e-9{return None;}
    Some(scores[0].1.clone())
}
pub fn evaluate(store:&Store,input:&[u8])->io::Result<Report>{
    if input.len()>65536{return Err(invalid("plan too large"));}
    let plan:Plan=serde_json::from_slice(input).map_err(io::Error::other)?;
    if plan.train.len()<4||plan.test.len()<2||plan.train.len()+plan.test.len()>128||plan.query.len()>800{return Err(invalid("invalid split sizes"));}
    let mut ids=BTreeSet::new();let mut texts=BTreeSet::new();let mut classes:BTreeMap<String,Class>=BTreeMap::new();let mut vocab=BTreeSet::new();
    let mut load=|e:&Example|->io::Result<BTreeSet<String>>{
        if e.label.trim()!=e.label||e.label.is_empty()||e.label.len()>64||e.label.chars().any(char::is_control)||!ids.insert(e.id.clone()){return Err(invalid("invalid label or repeated revision"));}
        let doc=store.read(&e.id)?;
        let words=tokens(&doc.text);
        if words.is_empty()||words.len()>4096{return Err(invalid("empty or oversized document vocabulary"));}
        // Set-based fingerprint intentionally rejects reordered identical word sets.
        let mut h=blake3::Hasher::new();for w in &words{h.update(w.as_bytes());h.update(b"\0");}
        if !texts.insert(h.finalize().to_hex().to_string()){return Err(invalid("duplicate normalized content across dataset"));}
        Ok(words)
    };
    for e in &plan.train{
        let words=load(e)?;
        let c=classes.entry(e.label.clone()).or_insert(Class{docs:0,counts:BTreeMap::new()});
        c.docs+=1;
        for w in words{vocab.insert(w.clone());*c.counts.entry(w).or_default()+=1;}
        if classes.len()>8||vocab.len()>8192{return Err(invalid("model capacity exceeded"));}
    }
    if classes.len()<2||classes.values().any(|c|c.docs<2){return Err(invalid("each class requires two training documents"));}
    let mut counts:BTreeMap<String,(usize,usize)>=BTreeMap::new();let mut predictions=Vec::new();
    for e in &plan.test{
        if !classes.contains_key(&e.label){return Err(invalid("unknown test label"));}
        let words=load(e)?;
        let predicted=predict(&words,&classes,&vocab,plan.train.len());
        let count=counts.entry(e.label.clone()).or_default();count.0+=1;
        if predicted.as_deref()==Some(e.label.as_str()){count.1+=1;}
        predictions.push(Prediction{id:e.id.clone(),actual:e.label.clone(),predicted});
    }
    if counts.len()!=classes.len(){return Err(invalid("test set must cover every class"));}
    let accuracy=counts.values().map(|x|x.1).sum::<usize>() as f64/plan.test.len() as f64;
    let balanced_accuracy=counts.values().map(|(n,c)|*c as f64/ *n as f64).sum::<f64>()/counts.len() as f64;
    let majority_baseline=counts.values().map(|x|x.0).max().unwrap_or(0) as f64/plan.test.len() as f64;
    let minimum=plan.test.len()>=20&&counts.values().all(|x|x.0>=4)&&accuracy>=0.8&&balanced_accuracy>=0.8&&accuracy>majority_baseline;
    let suggestion=if minimum{predict(&tokens(&plan.query),&classes,&vocab,plan.train.len())}else{None};
    Ok(Report{algorithm:"binary-word multinomial naive Bayes",train_rows:plan.train.len(),test_rows:plan.test.len(),vocabulary:vocab.len(),accuracy,balanced_accuracy,majority_baseline,predictions,candidate_meets_minimum:minimum,suggestion,activated:false})
}
#[cfg(test)]
mod tests{
    use super::*;
    use crate::{Capsule,Revision,SignedRevision};
    use ed25519_dalek::SigningKey;
    #[test]
    fn supervised_split_and_abstention(){
        let t=tempfile::tempdir().unwrap();let s=Store::open(t.path()).unwrap();let key=SigningKey::from_bytes(&[42;32]);
        let mut examples=Vec::new();
        for (label,text) in [("water","river water blue"),("water","river water stream"),("land","soil tree roots"),("land","soil tree field"),("water","river water lake"),("land","soil tree garden")]{
            let signed=SignedRevision::sign(Revision{title:label.into(),object:blake3::hash(text.as_bytes()).to_hex().to_string(),parents:vec![],sources:vec![]},&key);
            let c=Capsule{format:"nexus-text-capsule-v1".into(),id:signed.id(),signed,text:text.into()};
            let id=s.import(&serde_json::to_vec(&c).unwrap()).unwrap();
            examples.push(serde_json::json!({"id":id,"label":label}));
        }
        let mut p=serde_json::json!({"train":examples[..4],"test":examples[4..],"query":"river water"});
        let r=evaluate(&s,&serde_json::to_vec(&p).unwrap()).unwrap();
        assert_eq!(r.accuracy,1.0);assert_eq!(r.balanced_accuracy,1.0);assert!(!r.candidate_meets_minimum&&!r.activated&&r.suggestion.is_none());
        p["test"][0]=examples[0].clone();assert!(evaluate(&s,&serde_json::to_vec(&p).unwrap()).is_err());
        // A larger synthetic holdout verifies the suggestion gate, not real-world quality.
        let mut test=Vec::new();
        for i in 0..10{
            for (label,terms) in [("water","river water"),("land","soil tree")]{
                let text=format!("{terms} unique holdout {i}");
                let signed=SignedRevision::sign(Revision{title:label.into(),object:blake3::hash(text.as_bytes()).to_hex().to_string(),parents:vec![],sources:vec![]},&key);
                let c=Capsule{format:"nexus-text-capsule-v1".into(),id:signed.id(),signed,text};
                let id=s.import(&serde_json::to_vec(&c).unwrap()).unwrap();
                test.push(serde_json::json!({"id":id,"label":label}));
            }
        }
        p["test"]=serde_json::json!(test);
        let r=evaluate(&s,&serde_json::to_vec(&p).unwrap()).unwrap();
        assert!(r.candidate_meets_minimum&&!r.activated);assert_eq!(r.suggestion.as_deref(),Some("water"));
        p["query"]=serde_json::json!("unseen");assert!(evaluate(&s,&serde_json::to_vec(&p).unwrap()).unwrap().suggestion.is_none());
    }
}
