//! Offline evidence report. Source assertions are not independently verified.
use crate::{history::History,identity::fingerprint,trust::{TrustStore,Status},attachments};
use serde::Serialize;
use std::{collections::BTreeSet,io};
#[derive(Serialize)]
pub struct Report{
    pub revision_id:String,
    pub author_fingerprint:String,
    pub signature_valid:bool,
    pub object_integrity_valid:bool,
    pub author_status:Status,
    pub ancestor_count:usize,
    pub declared_sources:BTreeSet<String>,
    pub verdict:&'static str,
}
pub fn assess(h:&History,id:&str,trust:&TrustStore)->io::Result<Report>{
    let r=h.read(id)?;
    attachments::validate(h,&r.revision)?;
    let ancestors=h.ancestors(id)?;
    let mut sources:BTreeSet<_>=r.revision.sources.iter().cloned().collect();
    for ancestor in &ancestors{
        let previous=h.read(ancestor)?;
        attachments::validate(h,&previous.revision)?;
        sources.extend(previous.revision.sources);
    }
    sources.remove(attachments::MARKER);
    Ok(Report{
        revision_id:id.into(),author_fingerprint:fingerprint(&r.author),
        signature_valid:true,object_integrity_valid:true,author_status:trust.status(&r.author),
        ancestor_count:ancestors.len(),declared_sources:sources,verdict:"unverified factual claims"
    })
}
