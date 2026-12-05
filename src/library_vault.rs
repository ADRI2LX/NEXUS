//! Bounded, authenticated complete signed-history snapshot.
//! No plaintext archive on disk. Restore is explicit and uses a new directory.
use crate::{backup, invalid, valid_id, get, put, history::History, knowledge::SignedRevision};
use serde::{Deserialize,Serialize};
use std::{collections::{BTreeMap,BTreeSet,VecDeque},fs,io::{self,Read,Write},path::{Path,PathBuf}};
use zeroize::Zeroizing;

const MAGIC:&[u8;8]=b"NXLIB001";
const MAX_ENTRIES:usize=8192;
const MAX_REVISION:usize=512*1024;
const MAX_EDGES:usize=65536;
const MAX_ATTACHMENT_WORK:usize=256*1024*1024;
#[derive(Debug,Serialize,PartialEq,Eq)]
pub struct Report{
    pub objects:usize,pub revisions:usize,pub attachment_revisions:usize,
    pub payload_bytes:usize,pub integrity_verified:bool,pub ancestry_complete:bool,
}
type Entries<'a>=BTreeMap<&'a str,&'a [u8]>;
struct Snapshot<'a>{objects:Entries<'a>,revisions:Entries<'a>}
#[derive(Deserialize,Serialize)]
#[serde(deny_unknown_fields)]
struct Manifest{format:String,length:u64,digest:String,chunks:Vec<String>}

fn take<'a>(input:&mut &'a [u8],n:usize)->io::Result<&'a [u8]>{
    if n>input.len(){return Err(invalid("truncated library snapshot"));}
    let (part,rest)=input.split_at(n);*input=rest;Ok(part)
}
fn parse(mut data:&[u8])->io::Result<Snapshot<'_>>{
    if data.len()>backup::MAX_BYTES || take(&mut data,8)?!=MAGIC{return Err(invalid("invalid library snapshot"));}
    let count=u32::from_be_bytes(take(&mut data,4)?.try_into().unwrap()) as usize;
    if count>MAX_ENTRIES{return Err(invalid("too many library entries"));}
    let mut result=Snapshot{objects:BTreeMap::new(),revisions:BTreeMap::new()};
    for _ in 0..count{
        let kind=take(&mut data,1)?[0];
        let id=std::str::from_utf8(take(&mut data,64)?).map_err(io::Error::other)?;
        if !valid_id(id){return Err(invalid("invalid entry ID"));}
        let length=u32::from_be_bytes(take(&mut data,4)?.try_into().unwrap()) as usize;
        if length>crate::MAX_OBJECT_BYTES || (kind==1 && length>MAX_REVISION){return Err(invalid("entry too large"));}
        let bytes=take(&mut data,length)?;
        if blake3::hash(bytes).to_hex().as_str()!=id{return Err(invalid("entry digest mismatch"));}
        let entries=match kind{0=>&mut result.objects,1=>&mut result.revisions,_=>return Err(invalid("unknown entry kind"))};
        if entries.insert(id,bytes).is_some(){return Err(invalid("duplicate entry"));}
    }
    if !data.is_empty(){return Err(invalid("trailing snapshot data"));}
    Ok(result)
}

fn validate(snapshot:&Snapshot<'_>,payload_bytes:usize)->io::Result<Report>{
    let mut remaining=BTreeMap::<&str,usize>::new();
    let mut children=BTreeMap::<&str,Vec<&str>>::new();
    let mut edges=0usize;
    let mut attachment_revisions=0;
    let mut attachment_work=0usize;
    let mut verified_attachments=BTreeSet::new();
    for (&id,&bytes) in &snapshot.revisions{
        let signed:SignedRevision=serde_json::from_slice(bytes).map_err(io::Error::other)?;
        if !signed.verify()||signed.id()!=id{return Err(invalid("invalid revision signature or ID"));}
        let rev=&signed.revision;
        let object=snapshot.objects.get(rev.object.as_str()).ok_or_else(||invalid("missing revision object"))?;
        if crate::attachments::is_attachment(rev){
            attachment_revisions+=1;
            if verified_attachments.insert(rev.object.clone()){
                let m:Manifest=serde_json::from_slice(object).map_err(io::Error::other)?;
                if m.format!="nexus-chunks-v1" || m.chunks.len()>crate::chunks::MAX_CHUNKS
                    || !valid_id(&m.digest) || m.length.div_ceil(crate::chunks::CHUNK_BYTES as u64)!=m.chunks.len() as u64
                    || m.length>MAX_ATTACHMENT_WORK as u64 {return Err(invalid("invalid or oversized attachment manifest"));}
                attachment_work=attachment_work.checked_add(m.length as usize).ok_or_else(||invalid("attachment work overflow"))?;
                if attachment_work>MAX_ATTACHMENT_WORK{return Err(invalid("attachment verification work exceeds limit"));}
                let mut left=m.length;let mut hash=blake3::Hasher::new();
                for chunk in m.chunks{
                    let data=snapshot.objects.get(chunk.as_str()).ok_or_else(||invalid("missing attachment chunk"))?;
                    let expected=left.min(crate::chunks::CHUNK_BYTES as u64);
                    if data.len() as u64!=expected{return Err(invalid("attachment chunk length mismatch"));}
                    left-=expected;hash.update(data);
                }
                if left!=0||hash.finalize().to_hex().as_str()!=m.digest{return Err(invalid("attachment digest mismatch"));}
            }
        }
        edges=edges.checked_add(rev.parents.len()).ok_or_else(||invalid("edge overflow"))?;
        if edges>MAX_EDGES{return Err(invalid("history edge limit"));}
        remaining.insert(id,rev.parents.len());
        for parent in &rev.parents{
            let (&canonical,_)=snapshot.revisions.get_key_value(parent.as_str()).ok_or_else(||invalid("missing parent revision"))?;
            children.entry(canonical).or_default().push(id);
        }
    }
    let mut ready:VecDeque<_>=remaining.iter().filter_map(|(&id,&n)|if n==0{Some(id)}else{None}).collect();
    let mut visited=0;
    while let Some(id)=ready.pop_front(){
        visited+=1;
        if let Some(list)=children.get(id){
            for child in list{
                let n=remaining.get_mut(child).ok_or_else(||invalid("invalid graph"))?;
                *n-=1;if *n==0{ready.push_back(child);}
            }
        }
    }
    if visited!=snapshot.revisions.len(){return Err(invalid("cyclic revision history"));}
    Ok(Report{objects:snapshot.objects.len(),revisions:snapshot.revisions.len(),attachment_revisions,payload_bytes,
        integrity_verified:true,ancestry_complete:true})
}

fn ids(root:&Path)->io::Result<Vec<String>>{
    if !fs::symlink_metadata(root)?.is_dir(){return Err(invalid("library directory required"));}
    let mut ids=Vec::new();
    for item in fs::read_dir(root)?{
        let item=item?;
        let id=item.file_name().into_string().map_err(|_|invalid("invalid library filename"))?;
        if !valid_id(&id)||!item.file_type()?.is_file(){return Err(invalid("unexpected library entry; stop writers before snapshot"));}
        if ids.len()>=MAX_ENTRIES{return Err(invalid("too many library entries"));}
        ids.push(id);
    }
    ids.sort();Ok(ids)
}
fn collect(h:&History)->io::Result<Zeroizing<Vec<u8>>>{
    let groups=[ids(&h.objects)?,ids(&h.revisions)?];
    let count=groups[0].len()+groups[1].len();
    if count>MAX_ENTRIES{return Err(invalid("too many library entries"));}
    let mut out=Zeroizing::new(MAGIC.to_vec());
    out.extend((count as u32).to_be_bytes());
    for (kind,(root,entries)) in [&h.objects,&h.revisions].into_iter().zip(groups.iter()).enumerate(){
        for id in entries{
            let meta=fs::symlink_metadata(root.join(id))?;
            let limit=if kind==1{MAX_REVISION}else{crate::MAX_OBJECT_BYTES};
            if meta.len()>limit as u64 || meta.len()>backup::MAX_BYTES.saturating_sub(out.len()+69) as u64{
                return Err(invalid("library snapshot exceeds size limit"));
            }
            let bytes=Zeroizing::new(get(root,id)?);
            if bytes.len()>limit || out.len()+69+bytes.len()>backup::MAX_BYTES{return Err(invalid("library snapshot exceeds size limit"));}
            out.push(kind as u8);out.extend(id.as_bytes());out.extend((bytes.len() as u32).to_be_bytes());out.extend(&*bytes);
        }
    }
    if ids(&h.objects)?!=groups[0]||ids(&h.revisions)?!=groups[1]{return Err(invalid("library changed during snapshot"));}
    validate(&parse(&out)?,out.len())?;
    Ok(out)
}
fn root_history(root:&Path)->io::Result<History>{
    if !fs::symlink_metadata(root)?.is_dir(){return Err(invalid("library root must be a directory"));}
    let h=History{objects:root.join("objects"),revisions:root.join("revisions")};
    for path in [&h.objects,&h.revisions]{
        if !fs::symlink_metadata(path)?.is_dir(){return Err(invalid("library subdirectory required"));}
    }
    Ok(h)
}
fn parent(path:&Path)->&Path{path.parent().filter(|p|!p.as_os_str().is_empty()).unwrap_or(Path::new("."))}
fn new_path(path:&Path)->io::Result<PathBuf>{
    let name=path.file_name().ok_or_else(||invalid("destination must have a filename"))?;
    let target=fs::canonicalize(parent(path))?.join(name);
    match fs::symlink_metadata(&target){
        Err(e) if e.kind()==io::ErrorKind::NotFound=>Ok(target),
        Err(e)=>Err(e),
        Ok(_)=>Err(io::Error::new(io::ErrorKind::AlreadyExists,"destination already exists")),
    }
}
fn read_envelope(path:&Path)->io::Result<Vec<u8>>{
    let meta=fs::symlink_metadata(path)?;
    if !meta.is_file()||meta.len()>backup::MAX_ENVELOPE_BYTES as u64{return Err(invalid("invalid library vault file"));}
    let mut bytes=Vec::new();
    fs::File::open(path)?.take(backup::MAX_ENVELOPE_BYTES as u64+1).read_to_end(&mut bytes)?;
    if bytes.len()>backup::MAX_ENVELOPE_BYTES{return Err(invalid("library vault exceeds limit"));}
    Ok(bytes)
}
pub fn create(root:&Path,target:&Path,password:&[u8])->io::Result<Report>{
    let h=root_history(root)?;
    let target=new_path(target)?;
    if target.starts_with(fs::canonicalize(root)?){return Err(invalid("vault must be outside source library"));}
    let payload=collect(&h)?;
    let report=validate(&parse(&payload)?,payload.len())?;
    let ciphertext=backup::seal(&payload,password)?;
    if *backup::open(&ciphertext,password)?!=*payload{return Err(invalid("vault verification failed"));}
    let mut file=tempfile::NamedTempFile::new_in(parent(&target))?;
    file.write_all(&ciphertext)?;file.as_file().sync_all()?;
    file.persist_noclobber(&target).map_err(|e|e.error)?;
    Ok(report)
}
pub fn verify(path:&Path,password:&[u8])->io::Result<Report>{
    let payload=backup::open(&read_envelope(path)?,password)?;
    validate(&parse(&payload)?,payload.len())
}
/// An authenticated read-only session. Holds only the bounded decrypted
/// snapshot in memory. It neither modifies the vault nor materializes a store.
#[derive(Serialize)]
pub struct PrivateProvenance{
    pub revision:crate::reader::Document,
    pub ancestor_count:usize,
    pub direct_children:Vec<String>,
    pub children_total:usize,
    pub authors:Vec<PrivateAuthorCount>,
    pub signature_verified:bool,
    pub factual_truth_verified:bool,
}
#[derive(Debug,Serialize)]
pub struct PrivateAuthorCount{pub fingerprint:String,pub revisions:usize}
#[derive(Debug,Serialize)]
pub struct PrivateQuote{
    pub source_revision:String,
    pub source_author:String,
    pub exact_match:bool,
    pub byte_offset:Option<usize>,
    pub context:Option<String>,
    pub factual_truth_verified:bool,
}
#[derive(Serialize)]
pub struct LineChange{
    pub kind:&'static str,
    pub line:usize,
    pub text:String,
    pub truncated:bool,
}
#[derive(Serialize)]
pub struct LineDiff{
    pub added:usize,pub removed:usize,
    pub changes:Vec<LineChange>,
    pub omitted_changes:usize,
}
#[derive(Serialize)]
pub struct PrivateComparison{
    pub before_id:String,pub after_id:String,
    pub before_title:String,pub after_title:String,
    pub before_author:String,pub after_author:String,
    pub same_content:bool,
    pub same_revision:bool,
    pub direct_child:bool,pub direct_parent:bool,
    pub sources_added:Vec<String>,pub sources_removed:Vec<String>,
    pub diff:Option<LineDiff>,
    pub diff_status:&'static str,
    pub factual_contradiction_assessed:bool,
}
// Deterministic bounded LCS over interned exact lines, retaining line endings.
// At most 1000 lines per document and 1,002,001 u16 cells. Large texts get
// metadata-only comparisons, not misleading partial equality claims.
fn line_diff(before:&str,after:&str)->Option<LineDiff>{
    if before.len()>128*1024||after.len()>128*1024{return None;}
    let a:Vec<&str>=before.split_inclusive('\n').take(1001).collect();
    let b:Vec<&str>=after.split_inclusive('\n').take(1001).collect();
    if a.len()>1000||b.len()>1000{return None;}
    let mut ids=BTreeMap::<&str,usize>::new();
    let mut intern=|line|{let next=ids.len();*ids.entry(line).or_insert(next)};
    let x:Vec<usize>=a.iter().map(|&line|intern(line)).collect();
    let y:Vec<usize>=b.iter().map(|&line|intern(line)).collect();
    let width=y.len()+1;
    let mut dp=vec![0u16;(x.len()+1)*width];
    for i in (0..x.len()).rev(){
        for j in (0..y.len()).rev(){
            dp[i*width+j]=if x[i]==y[j]{1+dp[(i+1)*width+j+1]}
                else{dp[(i+1)*width+j].max(dp[i*width+j+1])};
        }
    }
    let mut result=LineDiff{added:0,removed:0,changes:vec![],omitted_changes:0};
    let(mut i,mut j)=(0,0);
    while i<x.len()||j<y.len(){
        if i<x.len()&&j<y.len()&&x[i]==y[j]{i+=1;j+=1;continue;}
        let (kind,line,text)=if i<x.len()&&(j==y.len()||dp[(i+1)*width+j]>=dp[i*width+j+1]){
            let old=i;i+=1;result.removed+=1;("removed",old+1,a[old])
        }else{
            let new=j;j+=1;result.added+=1;("added",new+1,b[new])
        };
        if result.changes.len()<200{
            let preview:String=text.chars().take(500).collect();
            result.changes.push(LineChange{kind,line,truncated:preview.len()<text.len(),text:preview});
        }else{result.omitted_changes+=1;}
    }
    Some(result)
}
#[derive(Serialize)]
pub struct FieldEvidence{
    pub revision_id:String,
    pub author:String,
    pub status:&'static str,
    pub occurrences:usize,
    pub line:Option<usize>,
    pub value:Option<String>,
    pub excerpt:Option<String>,
}
#[derive(Serialize)]
pub struct FieldComparison{
    pub field:String,
    pub before:FieldEvidence,
    pub after:FieldEvidence,
    pub context:Option<ContextEvidence>,
    pub measurement:Option<MeasurementComparison>,
    pub temporal:Option<TemporalComparison>,
    pub uncertainty:Option<UncertaintyComparison>,
    pub verdict:&'static str,
    pub factual_truth_verified:bool,
    pub semantic_contradiction_assessed:bool,
}
#[derive(Serialize)]
pub struct ContextEvidence{
    pub label:String,
    pub before:FieldEvidence,
    pub after:FieldEvidence,
    pub status:&'static str,
}
/// Finite allowlist of exact conversions. Integer arithmetic in trillionths
/// of the base unit (m, g, s) avoids binary floating point and rounding.
#[derive(Serialize)]
pub struct MeasurementComparison{
    pub status:&'static str,
    pub before_dimension:&'static str,
    pub after_dimension:&'static str,
    pub before_normalized:String,
    pub after_normalized:String,
    pub before_unit:&'static str,
    pub after_unit:&'static str,
}
struct Measurement{scaled:i128,dimension:&'static str,unit:&'static str}
fn measurement(value:&str)->Option<Measurement>{
    if value.len()>80{return None;}
    let mut parts=value.split_whitespace();
    let raw=parts.next()?;
    let (dimension,unit,numerator,divisor)=match parts.next(){
        None=>("number","",1i128,1i128),
        Some("mm")=>("length","m",1,1000),
        Some("cm")=>("length","m",1,100),
        Some("m")=>("length","m",1,1),
        Some("km")=>("length","m",1000,1),
        Some("mg")=>("mass","g",1,1000),
        Some("g")=>("mass","g",1,1),
        Some("kg")=>("mass","g",1000,1),
        Some("ms")=>("time","s",1,1000),
        Some("s")=>("time","s",1,1),
        Some("min")=>("time","s",60,1),
        Some("h")=>("time","s",3600,1),
        _=>return None,
    };
    if parts.next().is_some(){return None;}
    let (negative,raw)=if let Some(s)=raw.strip_prefix('-'){(true,s)}
        else{(false,raw.strip_prefix('+').unwrap_or(raw))};
    let (whole,fraction)=raw.split_once('.').unwrap_or((raw,""));
    if whole.is_empty()||whole.len()+fraction.len()>18||fraction.len()>9||
        (raw.contains('.')&&fraction.is_empty())||
        !whole.bytes().chain(fraction.bytes()).all(|c|c.is_ascii_digit()){return None;}
    let digits=format!("{whole}{fraction}").parse::<i128>().ok()?;
    let factor=10i128.pow((12-fraction.len()) as u32);
    let scaled=digits.checked_mul(factor)?.checked_mul(numerator)?.checked_div(divisor)?;
    // The minimum scaling factor is 1000, divisible by every allowed divisor.
    Some(Measurement{scaled:if negative{-scaled}else{scaled},dimension,unit})
}
fn display_measurement(scaled:i128)->String{
    let magnitude=scaled.abs();let whole=magnitude/1_000_000_000_000;
    let fractional=magnitude%1_000_000_000_000;
    let sign=if scaled<0{"-"}else{""};
    if fractional==0{return format!("{sign}{whole}");}
    let digits=format!("{fractional:012}");
    format!("{sign}{whole}.{}",digits.trim_end_matches('0'))
}
fn compare_measurements(before:&FieldEvidence,after:&FieldEvidence)->Option<MeasurementComparison>{
    let a=measurement(before.value.as_deref()?)?;
    let b=measurement(after.value.as_deref()?)?;
    let status=if a.dimension!=b.dimension{"incompatible_dimensions"}
        else if a.scaled==b.scaled{"numeric_agreement"}else{"numeric_discrepancy"};
    Some(MeasurementComparison{status,before_dimension:a.dimension,after_dimension:b.dimension,
        before_normalized:display_measurement(a.scaled),after_normalized:display_measurement(b.scaled),
        before_unit:a.unit,after_unit:b.unit})
}
/// Explicit symmetric margins only. No confidence level, standard deviation,
/// independence or statistical significance is inferred from interval overlap.
struct UncertainMeasurement{center:Measurement,radius:i128}
#[derive(Serialize)]
pub struct UncertaintyComparison{
    pub status:&'static str,
    pub before_dimension:&'static str,pub after_dimension:&'static str,
    pub before_unit:&'static str,pub after_unit:&'static str,
    pub before_low:String,pub before_high:String,
    pub after_low:String,pub after_high:String,
}
fn uncertain_measurement(value:&str)->Option<UncertainMeasurement>{
    if value.len()>180{return None;}
    let (left,right)=value.split_once('±').or_else(||value.split_once("+/-"))?;
    let left=left.trim();let right=right.trim();
    // Accepted forms: 24 ± 2, 24 ± 2 m, 24 m ± 2 m.
    // Only a trailing explicit unit may be shared with a unitless center.
    let radius=measurement(right)?;
    if radius.scaled<0{return None;}
    let mut center=measurement(left)?;
    if center.dimension=="number"&&radius.dimension!="number"{
        let unit=right.split_whitespace().nth(1)?;
        center=measurement(&format!("{left} {unit}"))?;
    }
    if center.dimension!=radius.dimension{return None;}
    Some(UncertainMeasurement{center,radius:radius.scaled})
}
fn compare_uncertainty(before:&FieldEvidence,after:&FieldEvidence)->Option<UncertaintyComparison>{
    let a=uncertain_measurement(before.value.as_deref()?)?;
    let b=uncertain_measurement(after.value.as_deref()?)?;
    let al=a.center.scaled.checked_sub(a.radius)?;
    let ah=a.center.scaled.checked_add(a.radius)?;
    let bl=b.center.scaled.checked_sub(b.radius)?;
    let bh=b.center.scaled.checked_add(b.radius)?;
    let status=if a.center.dimension!=b.center.dimension{"uncertainty_incompatible"}
        else if al==bl&&ah==bh{"uncertainty_equal"}
        else if ah<bl||bh<al{"uncertainty_disjoint"}
        else{"uncertainty_overlap"};
    Some(UncertaintyComparison{status,before_dimension:a.center.dimension,after_dimension:b.center.dimension,
        before_unit:a.center.unit,after_unit:b.center.unit,
        before_low:display_measurement(al),before_high:display_measurement(ah),
        after_low:display_measurement(bl),after_high:display_measurement(bh)})
}
/// Gregorian calendar days, encoded as YYYYMMDD for exact ordering.
/// Closed intervals are inclusive at both endpoints.
#[derive(Clone,Copy,PartialEq,Eq)]
struct DateRange{start:u32,end:u32}
#[derive(Serialize)]
pub struct TemporalComparison{
    pub status:&'static str,
    pub before_start:String,pub before_end:String,
    pub after_start:String,pub after_end:String,
}
fn calendar_day(value:&str)->Option<u32>{
    let b=value.as_bytes();
    if b.len()!=10||b[4]!=b'-'||b[7]!=b'-'||
        !b.iter().enumerate().all(|(i,c)|i==4||i==7||c.is_ascii_digit()){return None;}
    let y=value[0..4].parse::<u32>().ok()?;
    let m=value[5..7].parse::<u32>().ok()?;
    let d=value[8..10].parse::<u32>().ok()?;
    if y==0{return None;}
    let max=match m{
        1|3|5|7|8|10|12=>31,
        4|6|9|11=>30,
        2 if y%4==0&&(y%100!=0||y%400==0)=>29,
        2=>28,
        _=>return None,
    };
    if d==0||d>max{return None;}
    Some(y*10000+m*100+d)
}
fn date_range(value:&str)->Option<DateRange>{
    let (start,end)=if let Some((a,b))=value.split_once('/') {
        (calendar_day(a)?,calendar_day(b)?)
    }else{
        let day=calendar_day(value)?;(day,day)
    };
    if start>end{return None;}
    Some(DateRange{start,end})
}
fn display_day(day:u32)->String{
    format!("{:04}-{:02}-{:02}",day/10000,(day/100)%100,day%100)
}
fn compare_ranges(a:DateRange,b:DateRange)->TemporalComparison{
    let status=if a==b{"temporal_agreement"}
        else if a.end<b.start||b.end<a.start{"temporal_disjoint"}
        else{"temporal_overlap"};
    TemporalComparison{status,before_start:display_day(a.start),before_end:display_day(a.end),
        after_start:display_day(b.start),after_end:display_day(b.end)}
}
fn compare_temporal(before:&FieldEvidence,after:&FieldEvidence)->Option<TemporalComparison>{
    Some(compare_ranges(date_range(before.value.as_deref()?)?,date_range(after.value.as_deref()?)?))
}
fn context_value_status(before:&FieldEvidence,after:&FieldEvidence)->&'static str{
    match (&before.value,&after.value){
        (Some(a),Some(b)) if a==b=>"matching",
        (Some(a),Some(b))=>{
            // A single day and an explicit one-day interval are equivalent.
            // Merely overlapping date ranges are not equivalent contexts.
            match (date_range(a),date_range(b)){
                (Some(x),Some(y)) if x==y=>"matching",
                _=>"different",
            }
        },
        _=>"unavailable",
    }
}
fn field_label_valid(label:&str)->bool{
    !label.is_empty()&&label.len()<=256&&label.trim()==label&&!label.contains(':')&&!label.chars().any(char::is_control)
}
fn field_verdict(before:&FieldEvidence,after:&FieldEvidence,context:Option<&ContextEvidence>)->&'static str{
    if let Some(context)=context{
        if context.status=="different"{return "context_mismatch";}
        if context.status!="matching"{return "context_unavailable";}
    }
    match (&before.value,&after.value){
        (Some(a),Some(b)) if a==b=>"literal_agreement",
        (Some(_),Some(_))=>"potential_discrepancy",
        _=>"inconclusive",
    }
}
/// Compare an explicitly chosen, case-sensitive field label. Only unique,
/// nonempty "label: value" lines qualify; repeated labels are ambiguous.
fn field_evidence(id:&str,author:String,body:Option<&str>,label:&str)->FieldEvidence{
    let mut result=FieldEvidence{revision_id:id.into(),author,status:"not_text",occurrences:0,line:None,value:None,excerpt:None};
    let Some(body)=body else{return result;};
    if body.len()>128*1024{result.status="text_limit";return result;}
    result.status="missing";
    for (index,line) in body.lines().enumerate(){
        let Some((key,value))=line.split_once(':') else{continue;};
        if key.trim()!=label{continue;}
        result.occurrences+=1;
        if result.occurrences>1{
            result.status="ambiguous";result.line=None;result.value=None;result.excerpt=None;
            continue;
        }
        let value=value.trim();
        if value.is_empty()||line.len()>4096||line.chars().any(|c|c.is_control()&&c!='\t'){
            result.status="invalid_value";continue;
        }
        result.status="unique";
        result.line=Some(index+1);
        result.value=Some(value.to_owned());
        result.excerpt=Some(line.to_owned());
    }
    result
}
pub struct ReadSession{payload:Zeroizing<Vec<u8>>,report:Report}
impl ReadSession{
    pub fn open(path:&Path,password:&[u8])->io::Result<Self>{
        let payload=backup::open(&read_envelope(path)?,password)?;
        let report=validate(&parse(&payload)?,payload.len())?;
        Ok(Self{payload,report})
    }
    pub fn report(&self)->&Report{&self.report}
    pub fn browse(&self,offset:usize,limit:usize)->io::Result<crate::library::Page>{
        if limit==0||limit>100||offset>MAX_ENTRIES{return Err(invalid("invalid page bounds"));}
        let snapshot=parse(&self.payload)?;
        let mut entries=Vec::new();
        for (&id,&bytes) in snapshot.revisions.iter().skip(offset).take(limit){
            let r:SignedRevision=serde_json::from_slice(bytes).map_err(io::Error::other)?;
            let attachment=crate::attachments::is_attachment(&r.revision);
            entries.push(crate::library::Entry{id:id.into(),title:r.revision.title,
                author:crate::identity::fingerprint(&r.author),parents:r.revision.parents.len(),
                sources:r.revision.sources.iter().filter(|s|s.as_str()!=crate::attachments::MARKER).count(),attachment});
        }
        Ok(crate::library::Page{total:snapshot.revisions.len(),offset,entries})
    }
    pub fn read(&self,id:&str)->io::Result<crate::reader::Document>{
        if !valid_id(id){return Err(invalid("invalid revision ID"));}
        let snapshot=parse(&self.payload)?;
        let r:SignedRevision=serde_json::from_slice(snapshot.revisions.get(id).ok_or_else(||invalid("revision not found"))?).map_err(io::Error::other)?;
        let bytes=snapshot.objects.get(r.revision.object.as_str()).ok_or_else(||invalid("missing revision object"))?;
        let (kind,text,truncated,length)=if crate::attachments::is_attachment(&r.revision){
            let m:Manifest=serde_json::from_slice(bytes).map_err(io::Error::other)?;
            ("attachment",None,false,m.length)
        }else{
            match std::str::from_utf8(bytes){
                Ok(body)=>{
                    let preview:String=body.chars().take(100_000).collect();
                    let truncated=preview.len()<body.len();
                    ("text",Some(preview),truncated,bytes.len() as u64)
                },
                Err(_)=>("binary",None,false,bytes.len() as u64)
            }
        };
        Ok(crate::reader::Document{id:id.into(),title:r.revision.title,
            author:crate::identity::fingerprint(&r.author),
            sources:r.revision.sources.into_iter().filter(|s|s!=crate::attachments::MARKER).collect(),
            parents:r.revision.parents,kind,text,truncated,bytes:length})
    }
    /// Authenticated revision graph; no network source verification implied.
    pub fn provenance(&self,id:&str)->io::Result<PrivateProvenance>{
        if !valid_id(id){return Err(invalid("invalid revision ID"));}
        let snapshot=parse(&self.payload)?;
        let mut graph=BTreeMap::new();
        let mut children=Vec::new();
        for (&rid,raw) in &snapshot.revisions{
            let r:SignedRevision=serde_json::from_slice(raw).map_err(io::Error::other)?;
            if r.revision.parents.iter().any(|p|p==id){children.push(rid.to_owned());}
            graph.insert(rid,r);
        }
        let mut revision=self.read(id)?;
        revision.text=None; // Provenance only; do not serialize the document body here.
        let mut seen=BTreeSet::new();
        let mut pending=vec![id.to_owned()];
        let mut authors=BTreeMap::<String,usize>::new();
        while let Some(rid)=pending.pop(){
            if !seen.insert(rid.clone()){continue;}
            let r=graph.get(rid.as_str()).ok_or_else(||invalid("missing ancestor"))?;
            *authors.entry(crate::identity::fingerprint(&r.author)).or_default()+=1;
            pending.extend(r.revision.parents.iter().cloned());
        }
        let children_total=children.len();children.truncate(100);
        Ok(PrivateProvenance{revision,ancestor_count:seen.len().saturating_sub(1),direct_children:children,children_total,
            authors:authors.into_iter().map(|(fingerprint,revisions)|PrivateAuthorCount{fingerprint,revisions}).collect(),
            signature_verified:true,factual_truth_verified:false})
    }
    /// Literal, case-sensitive search of the complete authenticated text object,
    /// not just the preview. Unicode byte offsets refer to the original object.
    pub fn quote(&self,id:&str,quote:&str)->io::Result<PrivateQuote>{
        if !valid_id(id)||quote.trim().is_empty()||quote.len()>8192{return Err(invalid("invalid quotation request"));}
        let snapshot=parse(&self.payload)?;
        let r:SignedRevision=serde_json::from_slice(snapshot.revisions.get(id).ok_or_else(||invalid("revision not found"))?).map_err(io::Error::other)?;
        if crate::attachments::is_attachment(&r.revision){return Err(invalid("attachment text not available"));}
        let body=std::str::from_utf8(snapshot.objects.get(r.revision.object.as_str()).ok_or_else(||invalid("missing object"))?).map_err(io::Error::other)?;
        let offset=body.find(quote);
        let context=offset.map(|start|{
            let mut a=start.saturating_sub(160);
            let mut b=(start+quote.len()+160).min(body.len());
            while !body.is_char_boundary(a){a+=1;}
            while !body.is_char_boundary(b){b-=1;}
            body[a..b].to_owned()
        });
        Ok(PrivateQuote{source_revision:id.into(),source_author:crate::identity::fingerprint(&r.author),
            exact_match:offset.is_some(),byte_offset:offset,context,factual_truth_verified:false})
    }
    /// Compare two immutable signed revisions in the same authenticated vault.
    /// Equality uses signed object IDs; textual diff is separately bounded.
    pub fn compare(&self,before:&str,after:&str)->io::Result<PrivateComparison>{
        if !valid_id(before)||!valid_id(after){return Err(invalid("invalid revision ID"));}
        let snapshot=parse(&self.payload)?;
        let a:SignedRevision=serde_json::from_slice(snapshot.revisions.get(before).ok_or_else(||invalid("before revision not found"))?).map_err(io::Error::other)?;
        let b:SignedRevision=serde_json::from_slice(snapshot.revisions.get(after).ok_or_else(||invalid("after revision not found"))?).map_err(io::Error::other)?;
        let ab=snapshot.objects.get(a.revision.object.as_str()).ok_or_else(||invalid("missing before object"))?;
        let bb=snapshot.objects.get(b.revision.object.as_str()).ok_or_else(||invalid("missing after object"))?;
        let attachment=crate::attachments::is_attachment(&a.revision)||crate::attachments::is_attachment(&b.revision);
        let (diff,diff_status)=if attachment{(None,"attachment_metadata_only")}else{
            match (std::str::from_utf8(ab),std::str::from_utf8(bb)){
                (Ok(old),Ok(new))=>match line_diff(old,new){Some(d)=>(Some(d),"complete_counts"),None=>(None,"text_limit")},
                _=>(None,"binary_metadata_only")
            }
        };
        let sa:BTreeSet<&str>=a.revision.sources.iter().map(String::as_str).filter(|s|*s!=crate::attachments::MARKER).collect();
        let sb:BTreeSet<&str>=b.revision.sources.iter().map(String::as_str).filter(|s|*s!=crate::attachments::MARKER).collect();
        let sources_added=sb.difference(&sa).map(|s|(*s).to_owned()).collect();
        let sources_removed=sa.difference(&sb).map(|s|(*s).to_owned()).collect();
        Ok(PrivateComparison{before_id:before.into(),after_id:after.into(),
            before_title:a.revision.title.clone(),after_title:b.revision.title.clone(),
            before_author:crate::identity::fingerprint(&a.author),after_author:crate::identity::fingerprint(&b.author),
            same_content:a.revision.object==b.revision.object,same_revision:before==after,
            direct_child:b.revision.parents.iter().any(|p|p==before),
            direct_parent:a.revision.parents.iter().any(|p|p==after),
            sources_added,sources_removed,diff,diff_status,factual_contradiction_assessed:false})
    }
    /// Authenticated structured discrepancy review, not a semantic classifier.
    pub fn compare_field(&self,before:&str,after:&str,label:&str)->io::Result<FieldComparison>{
        self.compare_field_scoped(before,after,label,None)
    }
    pub fn compare_field_scoped(&self,before:&str,after:&str,label:&str,context_label:Option<&str>)->io::Result<FieldComparison>{
        if !valid_id(before)||!valid_id(after)||!field_label_valid(label)||
            context_label.is_some_and(|scope|!field_label_valid(scope)||scope==label){
            return Err(invalid("invalid field comparison request"));
        }
        let snapshot=parse(&self.payload)?;
        let inspect=|id:&str|->io::Result<(FieldEvidence,Option<FieldEvidence>)>{
            let r:SignedRevision=serde_json::from_slice(snapshot.revisions.get(id).ok_or_else(||invalid("revision not found"))?).map_err(io::Error::other)?;
            let bytes=snapshot.objects.get(r.revision.object.as_str()).ok_or_else(||invalid("missing object"))?;
            let text=if crate::attachments::is_attachment(&r.revision){None}else{std::str::from_utf8(bytes).ok()};
            let author=crate::identity::fingerprint(&r.author);
            let context=context_label.map(|scope|field_evidence(id,author.clone(),text,scope));
            Ok((field_evidence(id,author,text,label),context))
        };
        let (before,bc)=inspect(before)?;let (after,ac)=inspect(after)?;
        let context=match (context_label,bc,ac){
            (Some(label),Some(before),Some(after))=>{
                let status=context_value_status(&before,&after);
                Some(ContextEvidence{label:label.into(),before,after,status})
            },
            (None,None,None)=>None,
            _=>return Err(invalid("inconsistent context evidence")),
        };
        let mut verdict=field_verdict(&before,&after,context.as_ref());
        // Do not bypass an explicit context gate with equivalent measurements.
        let measurement=if matches!(verdict,"literal_agreement"|"potential_discrepancy"){
            compare_measurements(&before,&after)
        }else{None};
        if let Some(result)=&measurement{verdict=result.status;}
        let temporal=if matches!(verdict,"literal_agreement"|"potential_discrepancy"){
            compare_temporal(&before,&after)
        }else{None};
        if let Some(result)=&temporal{verdict=result.status;}
        let uncertainty=if matches!(verdict,"literal_agreement"|"potential_discrepancy"){
            compare_uncertainty(&before,&after)
        }else{None};
        if let Some(result)=&uncertainty{verdict=result.status;}
        Ok(FieldComparison{field:label.into(),before,after,context,measurement,temporal,uncertainty,verdict,factual_truth_verified:false,semantic_contradiction_assessed:false})
    }
    pub fn search(&self,query:&str,limit:usize)->io::Result<Vec<crate::search::Hit>>{
        if limit==0||limit>100{return Err(invalid("invalid search limit"));}
        let terms=crate::search::query_terms(query)?;
        if terms.is_empty(){return Ok(Vec::new());}
        let snapshot=parse(&self.payload)?;
        let mut hits=Vec::new();
        let mut work=0usize;
        for (&id,&raw) in &snapshot.revisions{
            let r:SignedRevision=serde_json::from_slice(raw).map_err(io::Error::other)?;
            let bytes=snapshot.objects.get(r.revision.object.as_str()).ok_or_else(||invalid("missing revision object"))?;
            // Repeated references can multiply the cost of UTF-8 validation.
            // Reject excessive total work instead of silently returning partial results.
            work=work.checked_add(raw.len()+bytes.len()).ok_or_else(||invalid("search work overflow"))?;
            if work>256*1024*1024{return Err(invalid("vault search work limit exceeded"));}
            if let Some(hit)=crate::search::rank(id.into(),r,bytes,&terms){hits.push(hit);}
        }
        hits.sort_by(|a,b|b.score.cmp(&a.score).then(a.id.cmp(&b.id)));
        hits.truncate(limit);
        Ok(hits)
    }
}

#[derive(Deserialize)]
#[serde(tag="action",rename_all="snake_case",deny_unknown_fields)]
enum PrivateQuery{Status,Browse{offset:usize,limit:usize},Read{id:String},Search{query:String,limit:usize},Provenance{id:String},Quote{id:String,quote:String},Compare{before:String,after:String},CompareField{before:String,after:String,label:String,#[serde(default)] context_label:Option<String>}}
/// Private local subprocess protocol: length-prefixed passphrase, then bounded JSON.
/// Paths are launcher-configured; document IDs and search queries stay off argv.
pub fn query_pipe(path:&Path)->io::Result<()>{
    let mut input=io::stdin().lock();
    let mut header=[0u8;4];input.read_exact(&mut header)?;
    let length=u32::from_be_bytes(header) as usize;
    if !(12..=1024).contains(&length){return Err(invalid("invalid passphrase length"));}
    let mut pass=Zeroizing::new(vec![0u8;length]);input.read_exact(&mut pass)?;
    let mut request=Zeroizing::new(Vec::new());
    input.take(32769).read_to_end(&mut request)?;
    if request.len()>32768{return Err(invalid("private query too large"));}
    let query:PrivateQuery=serde_json::from_slice(&request).map_err(|_|invalid("invalid private query"))?;
    let session=ReadSession::open(path,&pass)?;
    let response=match query{
        PrivateQuery::Status=>serde_json::to_vec(session.report()),
        PrivateQuery::Browse{offset,limit}=>serde_json::to_vec(&session.browse(offset,limit)?),
        PrivateQuery::Read{id}=>serde_json::to_vec(&session.read(&id)?),
        PrivateQuery::Search{query,limit}=>serde_json::to_vec(&session.search(&query,limit)?),
        PrivateQuery::Provenance{id}=>serde_json::to_vec(&session.provenance(&id)?),
        PrivateQuery::Quote{id,quote}=>serde_json::to_vec(&session.quote(&id,&quote)?),
        PrivateQuery::Compare{before,after}=>serde_json::to_vec(&session.compare(&before,&after)?),
        PrivateQuery::CompareField{before,after,label,context_label}=>serde_json::to_vec(&session.compare_field_scoped(&before,&after,&label,context_label.as_deref())?),
    }.map_err(io::Error::other)?;
    if response.len()>8*1024*1024{return Err(invalid("private response too large"));}
    io::stdout().lock().write_all(&response)
}

#[derive(Deserialize)]
#[serde(tag="action",rename_all="snake_case",deny_unknown_fields)]
enum PrivateWrite{Author,Publish{expected_author:String,publication:Publication}}
fn pipe_secret(input:&mut impl Read)->io::Result<Zeroizing<Vec<u8>>>{
    let mut header=[0u8;4];input.read_exact(&mut header)?;
    let length=u32::from_be_bytes(header) as usize;
    if !(12..=1024).contains(&length){return Err(invalid("invalid passphrase length"));}
    let mut secret=Zeroizing::new(vec![0u8;length]);input.read_exact(&mut secret)?;Ok(secret)
}
/// Separate opt-in write protocol. The author key must be password-protected.
pub fn publish_pipe(path:&Path,key_path:&Path)->io::Result<()>{
    let mut input=io::stdin().lock();
    let password=pipe_secret(&mut input)?;
    let key_password=pipe_secret(&mut input)?;
    let mut raw=Zeroizing::new(Vec::new());
    input.take(MAX_PUBLICATION as u64+1).read_to_end(&mut raw)?;
    if raw.len()>MAX_PUBLICATION{return Err(invalid("private publication request too large"));}
    let request:PrivateWrite=serde_json::from_slice(&raw).map_err(|_|invalid("invalid private publication request"))?;
    if !fs::symlink_metadata(key_path)?.is_file(){return Err(invalid("protected author key must be regular"));}
    let mut envelope=Zeroizing::new(Vec::new());
    fs::File::open(key_path)?.take(97).read_to_end(&mut envelope)?;
    let key=crate::keyvault::open(&envelope,&key_password)?;
    let author=crate::identity::fingerprint(&key.verifying_key().to_bytes());
    let result=match request{
        PrivateWrite::Author=>{
            verify(path,&password)?;
            serde_json::json!({"author_fingerprint":author})
        },
        PrivateWrite::Publish{expected_author,publication}=>{
            if expected_author!=author{return Err(invalid("configured signing identity changed; restart and review"));}
            serde_json::to_value(publish(path,&password,&key,&publication)?).map_err(io::Error::other)?
        },
    };
    serde_json::to_writer(io::stdout().lock(),&result).map_err(io::Error::other)
}

const WEB_ATTACHMENT_MAX:usize=8*1024*1024;
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct AttachmentRequest{expected_author:String,title:String,parents:Vec<String>}
/// Password frames, bounded JSON metadata frame, then raw attachment bytes.
pub fn attach_pipe(path:&Path,key_path:&Path)->io::Result<()>{
    let mut input=io::stdin().lock();
    let password=pipe_secret(&mut input)?;
    let key_password=pipe_secret(&mut input)?;
    let mut header=[0u8;4];input.read_exact(&mut header)?;
    let length=u32::from_be_bytes(header) as usize;
    if !(1..=32768).contains(&length){return Err(invalid("invalid attachment metadata size"));}
    let mut metadata=Zeroizing::new(vec![0;length]);input.read_exact(&mut metadata)?;
    let request:AttachmentRequest=serde_json::from_slice(&metadata).map_err(|_|invalid("invalid attachment metadata"))?;
    let mut data=Zeroizing::new(Vec::new());
    input.take(WEB_ATTACHMENT_MAX as u64+1).read_to_end(&mut data)?;
    if data.len()>WEB_ATTACHMENT_MAX{return Err(invalid("attachment exceeds Web limit"));}
    if !fs::symlink_metadata(key_path)?.is_file(){return Err(invalid("protected key must be regular"));}
    let mut envelope=Zeroizing::new(Vec::new());
    fs::File::open(key_path)?.take(97).read_to_end(&mut envelope)?;
    let key=crate::keyvault::open(&envelope,&key_password)?;
    if crate::identity::fingerprint(&key.verifying_key().to_bytes())!=request.expected_author{
        return Err(invalid("configured signing identity changed"));
    }
    let report=publish_attachment(path,&password,&key,&request.title,request.parents,&data)?;
    serde_json::to_writer(io::stdout().lock(),&report).map_err(io::Error::other)
}
/// Return a fully validated attachment only, never a filesystem path or MIME.
pub fn attachment_pipe(path:&Path)->io::Result<()>{
    let mut input=io::stdin().lock();
    let password=pipe_secret(&mut input)?;
    let mut raw=Zeroizing::new(Vec::new());
    input.take(65).read_to_end(&mut raw)?;
    let id=std::str::from_utf8(&raw).map_err(io::Error::other)?;
    if !valid_id(id){return Err(invalid("invalid attachment revision ID"));}
    let session=ReadSession::open(path,&password)?;
    let snapshot=parse(&session.payload)?;
    let revision:SignedRevision=serde_json::from_slice(snapshot.revisions.get(id).ok_or_else(||invalid("revision not found"))?).map_err(io::Error::other)?;
    if !crate::attachments::is_attachment(&revision.revision){return Err(invalid("not an attachment"));}
    let manifest:Manifest=serde_json::from_slice(snapshot.objects.get(revision.revision.object.as_str()).ok_or_else(||invalid("missing manifest"))?).map_err(io::Error::other)?;
    if manifest.length>WEB_ATTACHMENT_MAX as u64{return Err(invalid("attachment exceeds Web limit"));}
    let mut output=io::stdout().lock();
    for chunk in manifest.chunks{
        output.write_all(snapshot.objects.get(chunk.as_str()).ok_or_else(||invalid("missing chunk"))?)?;
    }
    Ok(())
}

/// Hidden terminal query and passphrase input; explicit JSON results on stdout.
pub fn query_interactive(path:&Path,action:&str,args:&[String])->io::Result<serde_json::Value>{
    let password=Zeroizing::new(rpassword::prompt_password("Library vault passphrase: ")?);
    let session=ReadSession::open(path,password.as_bytes())?;
    let value=match (action,args){
        ("browse",[offset,limit])=>serde_json::to_value(session.browse(
            offset.parse().map_err(|_|invalid("invalid offset"))?,
            limit.parse().map_err(|_|invalid("invalid limit"))?)?),
        ("read",[id])=>serde_json::to_value(session.read(id)?),
        ("search",[limit])=>{
            let query=Zeroizing::new(rpassword::prompt_password("Private search query (hidden): ")?);
            serde_json::to_value(session.search(&query,limit.parse().map_err(|_|invalid("invalid limit"))?)?)
        },
        _=>return Err(invalid("invalid vault query arguments")),
    }.map_err(io::Error::other)?;
    // Bound terminal response size independently of the encrypted file size.
    if serde_json::to_vec(&value).map_err(io::Error::other)?.len()>8*1024*1024{
        return Err(invalid("vault response too large; use a smaller page"));
    }
    Ok(value)
}

/// Append-only signed text publication. No plaintext temporary files.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Publication{
    pub title:String,pub text:String,
    #[serde(default)] pub parents:Vec<String>,
    #[serde(default)] pub sources:Vec<String>,
}
#[derive(Debug,Serialize)]
pub struct PublicationReport{
    pub revision_id:String,pub object_id:String,pub author_fingerprint:String,
    pub changed:bool,pub library:Report,
}
const MAX_PUBLICATION:usize=1024*1024;
impl Publication{
    fn validate(&self)->io::Result<()>{
        if self.title.trim().is_empty()||self.title.len()>800||self.title.contains('\0')
            ||self.text.trim().is_empty()||self.text.len()>128*1024||self.text.contains('\0')
            ||self.parents.len()>128||self.sources.len()>128
            ||self.parents.iter().any(|p|!valid_id(p))
            ||self.parents.iter().collect::<BTreeSet<_>>().len()!=self.parents.len()
            ||self.sources.iter().any(|s|s.is_empty()||s.len()>4096||s.contains('\0')||s.contains('\n')||s.contains('\r')||s.starts_with("urn:nexus:")){
            return Err(invalid("invalid private publication fields"));
        }
        Ok(())
    }
}
/// A cooperating writer must acquire the exclusive sibling lock before opening
/// the snapshot. A process crash leaves the lock for explicit operator recovery.
struct WriterLock{path:PathBuf,_file:Option<fs::File>}
impl WriterLock{
    fn acquire(vault:&Path)->io::Result<Self>{
        let mut name=vault.file_name().ok_or_else(||invalid("invalid vault filename"))?.to_os_string();
        name.push(".writer-lock");
        let path=parent(vault).join(name);
        let mut options=fs::OpenOptions::new();
        options.write(true).create_new(true);
        #[cfg(unix)] {use std::os::unix::fs::OpenOptionsExt;options.mode(0o600);}
        let file=options.open(&path)?;
        Ok(Self{path,_file:Some(file)})
    }
}
impl Drop for WriterLock{
    fn drop(&mut self){
        // Close before removing on Windows.
        drop(self._file.take());let _=fs::remove_file(&self.path);
    }
}
fn append_record(out:&mut Vec<u8>,kind:u8,id:&str,bytes:&[u8])->io::Result<()>{
    if !valid_id(id)||bytes.len()>crate::MAX_OBJECT_BYTES
        ||(kind==1&&bytes.len()>MAX_REVISION)
        ||out.len()+69+bytes.len()>backup::MAX_BYTES{
        return Err(invalid("new snapshot exceeds bounds"));
    }
    out.push(kind);out.extend(id.as_bytes());out.extend((bytes.len() as u32).to_be_bytes());out.extend(bytes);Ok(())
}
pub fn publish(path:&Path,password:&[u8],key:&ed25519_dalek::SigningKey,request:&Publication)->io::Result<PublicationReport>{
    request.validate()?;
    if !fs::symlink_metadata(path)?.is_file(){return Err(invalid("vault must be a regular file"));}
    // Canonicalize the parent, not the final component, to reject symlinks.
    let path=fs::canonicalize(parent(path))?.join(path.file_name().ok_or_else(||invalid("invalid vault filename"))?);
    let _lock=WriterLock::acquire(&path)?;
    let original=read_envelope(&path)?;
    let plain=backup::open(&original,password)?;
    let snapshot=parse(&plain)?;
    let original_report=validate(&snapshot,plain.len())?;
    for id in &request.parents{
        if !snapshot.revisions.contains_key(id.as_str()){return Err(invalid("missing publication parent"));}
    }
    let object_id=blake3::hash(request.text.as_bytes()).to_hex().to_string();
    let signed=SignedRevision::sign(crate::knowledge::Revision{
        title:request.title.clone(),object:object_id.clone(),parents:request.parents.clone(),sources:request.sources.clone(),
    },key);
    let revision_id=signed.id();
    let author_fingerprint=crate::identity::fingerprint(&signed.author);
    if snapshot.revisions.contains_key(revision_id.as_str()){
        return Ok(PublicationReport{revision_id,object_id,author_fingerprint,changed:false,library:original_report});
    }
    let revision=Zeroizing::new(serde_json::to_vec(&signed).map_err(io::Error::other)?);
    let add_object=!snapshot.objects.contains_key(object_id.as_str());
    let count=snapshot.objects.len()+snapshot.revisions.len()+1+usize::from(add_object);
    if count>MAX_ENTRIES{return Err(invalid("library entry limit exceeded"));}
    // Preserve every old record byte for byte. Only the record count and new
    // append-only records differ from the authenticated previous payload.
    let extra=69+revision.len()+if add_object{69+request.text.len()}else{0};
    if plain.len()+extra>backup::MAX_BYTES{return Err(invalid("library snapshot exceeds size limit"));}
    let mut candidate=Zeroizing::new(Vec::with_capacity(plain.len()+extra));
    candidate.extend_from_slice(&plain);
    candidate[8..12].copy_from_slice(&(count as u32).to_be_bytes());
    if add_object{append_record(&mut candidate,0,&object_id,request.text.as_bytes())?;}
    append_record(&mut candidate,1,&revision_id,&revision)?;
    let report=commit_candidate(&path,&original,&candidate,password)?;
    Ok(PublicationReport{revision_id,object_id,author_fingerprint,changed:true,library:report})
}

/// All in-place writers share the same lock, full validation, and
/// authenticated atomic publication path.
fn commit_candidate(path:&Path,original:&[u8],candidate:&[u8],password:&[u8])->io::Result<Report>{
    let report=validate(&parse(candidate)?,candidate.len())?;
    let ciphertext=backup::seal(candidate,password)?;
    if backup::open(&ciphertext,password)?.as_slice()!=candidate{
        return Err(invalid("candidate authentication verification failed"));
    }
    let mut tmp=tempfile::NamedTempFile::new_in(parent(path))?;
    tmp.write_all(&ciphertext)?;tmp.as_file().sync_all()?;
    if read_envelope(path)?.as_slice()!=original{return Err(invalid("vault changed; retry from current version"));}
    tmp.persist(path).map_err(|e|e.error)?;
    Ok(report)
}
fn existing_path(path:&Path)->io::Result<PathBuf>{
    if !fs::symlink_metadata(path)?.is_file(){return Err(invalid("vault must be a regular file"));}
    Ok(fs::canonicalize(parent(path))?.join(path.file_name().ok_or_else(||invalid("invalid vault filename"))?))
}

/// Union of immutable records, with byte-for-byte equality for duplicates.
/// Compute exact space before copying sensitive payloads into a new allocation.
fn union_payload(base:&[u8],current:&Snapshot<'_>,incoming:&Snapshot<'_>)->io::Result<(Zeroizing<Vec<u8>>,usize,usize)>{
    let mut additions=Vec::new();
    let mut total=base.len();let mut counts=[0usize;2];
    for (kind,(existing,new)) in [(&current.objects,&incoming.objects),(&current.revisions,&incoming.revisions)].into_iter().enumerate(){
        for (&id,&data) in new{
            if let Some(&old)=existing.get(id){
                if old!=data{return Err(invalid("conflicting content ID"));}
                continue;
            }
            total=total.checked_add(69+data.len()).ok_or_else(||invalid("snapshot size overflow"))?;
            if total>backup::MAX_BYTES{return Err(invalid("merged snapshot exceeds size limit"));}
            counts[kind]+=1;
            additions.push((kind as u8,id,data));
        }
    }
    let count=current.objects.len()+current.revisions.len()+additions.len();
    if count>MAX_ENTRIES{return Err(invalid("merged snapshot exceeds entry limit"));}
    let mut candidate=Zeroizing::new(Vec::with_capacity(total));
    candidate.extend_from_slice(base);
    candidate[8..12].copy_from_slice(&(count as u32).to_be_bytes());
    for (kind,id,data) in additions{append_record(&mut candidate,kind,id,data)?;}
    Ok((candidate,counts[0],counts[1]))
}

#[derive(Debug,Serialize)]
pub struct MergeReport{
    pub added_objects:usize,pub added_revisions:usize,pub changed:bool,pub library:Report,
}
/// Explicit local merge. No network exposure; both snapshots authenticate
/// independently, and the incoming vault is not modified.
pub fn merge(destination:&Path,destination_password:&[u8],source:&Path,source_password:&[u8])->io::Result<MergeReport>{
    let destination=existing_path(destination)?;
    let source=existing_path(source)?;
    if destination==source{return Err(invalid("source and destination must be distinct"));}
    let _lock=WriterLock::acquire(&destination)?;
    let original=read_envelope(&destination)?;
    let base=backup::open(&original,destination_password)?;
    let current=parse(&base)?;
    let old_report=validate(&current,base.len())?;
    let incoming_bytes=backup::open(&read_envelope(&source)?,source_password)?;
    let incoming=parse(&incoming_bytes)?;
    validate(&incoming,incoming_bytes.len())?;
    let (candidate,added_objects,added_revisions)=union_payload(&base,&current,&incoming)?;
    let changed=added_objects!=0||added_revisions!=0;
    let library=if changed{commit_candidate(&destination,&original,&candidate,destination_password)?}else{old_report};
    Ok(MergeReport{added_objects,added_revisions,changed,library})
}

/// Select only requested signed revisions, their transitive parents and
/// the referenced objects/chunks. Unrelated revisions and orphan data stay private.
fn select<'a>(source:&Snapshot<'a>,heads:&[String])->io::Result<Snapshot<'a>>{
    if heads.is_empty()||heads.len()>128||heads.iter().any(|id|!valid_id(id))
        ||heads.iter().collect::<BTreeSet<_>>().len()!=heads.len(){
        return Err(invalid("select 1–128 distinct revision IDs"));
    }
    let mut result=Snapshot{objects:BTreeMap::new(),revisions:BTreeMap::new()};
    let mut pending:VecDeque<String>=heads.iter().cloned().collect();
    let mut manifests=BTreeSet::new();
    while let Some(id)=pending.pop_front(){
        if result.revisions.contains_key(id.as_str()){continue;}
        let (&canonical,&raw)=source.revisions.get_key_value(id.as_str()).ok_or_else(||invalid("selected revision missing"))?;
        let signed:SignedRevision=serde_json::from_slice(raw).map_err(io::Error::other)?;
        result.revisions.insert(canonical,raw);
        let (&object_id,&object)=source.objects.get_key_value(signed.revision.object.as_str()).ok_or_else(||invalid("selected object missing"))?;
        result.objects.insert(object_id,object);
        if crate::attachments::is_attachment(&signed.revision)&&manifests.insert(object_id){
            let m:Manifest=serde_json::from_slice(object).map_err(io::Error::other)?;
            for chunk in m.chunks{
                let (&cid,&bytes)=source.objects.get_key_value(chunk.as_str()).ok_or_else(||invalid("selected chunk missing"))?;
                result.objects.insert(cid,bytes);
            }
        }
        pending.extend(signed.revision.parents);
    }
    Ok(result)
}
fn encode_selection(snapshot:&Snapshot<'_>)->io::Result<Zeroizing<Vec<u8>>>{
    let count=snapshot.objects.len()+snapshot.revisions.len();
    if count>MAX_ENTRIES{return Err(invalid("selection exceeds entry limit"));}
    let mut size=12usize;
    for data in snapshot.objects.values().chain(snapshot.revisions.values()){
        size=size.checked_add(69+data.len()).ok_or_else(||invalid("selection size overflow"))?;
        if size>backup::MAX_BYTES{return Err(invalid("selection exceeds size limit"));}
    }
    let mut out=Zeroizing::new(Vec::with_capacity(size));
    out.extend_from_slice(MAGIC);out.extend((count as u32).to_be_bytes());
    for (kind,entries) in [&snapshot.objects,&snapshot.revisions].into_iter().enumerate(){
        for (&id,&data) in entries{append_record(&mut out,kind as u8,id,data)?;}
    }
    validate(&parse(&out)?,out.len())?;
    Ok(out)
}
#[derive(Debug,Serialize)]
pub struct SelectionReport{
    pub source_ciphertext_blake3:String,
    pub selection_approval_blake3:String,
    pub requested:Vec<String>,
    pub included_revisions:Vec<String>,
    pub author_fingerprints:Vec<String>,
    pub library:Report,
    pub author_trust_verified:bool,
}
fn describe_selection(selected:&Snapshot<'_>,heads:&[String],ciphertext:&[u8])->io::Result<SelectionReport>{
    let mut authors=BTreeSet::new();
    for &raw in selected.revisions.values(){
        let signed:SignedRevision=serde_json::from_slice(raw).map_err(io::Error::other)?;
        authors.insert(crate::identity::fingerprint(&signed.author));
    }
    let size=selected.objects.values().chain(selected.revisions.values()).try_fold(12usize,|n,data|
        n.checked_add(69+data.len()).ok_or_else(||invalid("selection size overflow")))?;
    let library=validate(selected,size)?;
    let source_ciphertext_blake3=blake3::hash(ciphertext).to_hex().to_string();
    let included_revisions:Vec<String>=selected.revisions.keys().map(|id|(*id).to_owned()).collect();
    // Domain separation and fixed-width validated IDs bind both the exact
    // source and the ordered request to the complete selected closure.
    let mut approval=blake3::Hasher::new();
    approval.update(b"NEXUS-SELECTION-APPROVAL-v1\0");
    approval.update(source_ciphertext_blake3.as_bytes());
    approval.update(&(heads.len() as u32).to_be_bytes());
    for id in heads{approval.update(id.as_bytes());}
    approval.update(&(included_revisions.len() as u32).to_be_bytes());
    for id in &included_revisions{approval.update(id.as_bytes());}
    Ok(SelectionReport{source_ciphertext_blake3,
        selection_approval_blake3:approval.finalize().to_hex().to_string(),
        requested:heads.to_vec(),included_revisions,author_fingerprints:authors.into_iter().collect(),library,author_trust_verified:false})
}
pub fn selection_plan(source:&Path,password:&[u8],heads:&[String])->io::Result<SelectionReport>{
    let ciphertext=read_envelope(source)?;
    let plain=backup::open(&ciphertext,password)?;
    let snapshot=parse(&plain)?;
    validate(&snapshot,plain.len())?;
    describe_selection(&select(&snapshot,heads)?,heads,&ciphertext)
}
fn check_selection_approval(report:&SelectionReport,expected:&str)->io::Result<()>{
    if !valid_id(expected)||report.selection_approval_blake3!=expected{
        return Err(invalid("source or selection changed since review; generate a new selection plan"));
    }
    Ok(())
}
/// Require every author in the selected closure to be explicitly trusted.
/// A trusted key is a local policy decision, not a claim of factual accuracy.
fn require_trusted(selected:&Snapshot<'_>,policy:&crate::trust::TrustStore)->io::Result<()>{
    for &raw in selected.revisions.values(){
        let signed:SignedRevision=serde_json::from_slice(raw).map_err(io::Error::other)?;
        if policy.status(&signed.author)!=crate::trust::Status::Trusted{
            return Err(invalid("selected revision has an unknown or blocked author"));
        }
    }
    Ok(())
}
/// Publish a separately encrypted share to a new file after the exact source
/// snapshot reviewed by the operator has been pinned.
pub fn export_selection(source:&Path,password:&[u8],output:&Path,new_password:&[u8],pin:&str,heads:&[String])->io::Result<SelectionReport>{
    let target=new_path(output)?;
    let ciphertext=read_envelope(source)?;
    let plain=backup::open(&ciphertext,password)?;
    let snapshot=parse(&plain)?;validate(&snapshot,plain.len())?;
    let selected=select(&snapshot,heads)?;
    let report=describe_selection(&selected,heads,&ciphertext)?;
    check_selection_approval(&report,pin)?;
    let payload=encode_selection(&selected)?;
    let sealed=backup::seal(&payload,new_password)?;
    if backup::open(&sealed,new_password)?.as_slice()!=payload.as_slice(){return Err(invalid("selection encryption verification failed"));}
    let mut tmp=tempfile::NamedTempFile::new_in(parent(&target))?;
    tmp.write_all(&sealed)?;tmp.as_file().sync_all()?;
    tmp.persist_noclobber(&target).map_err(|e|e.error)?;
    Ok(report)
}
/// Selective import, authenticated independently and pinned to the reviewed
/// source ciphertext. The destination retains every prior record.
pub fn merge_selection(destination:&Path,destination_password:&[u8],source:&Path,source_password:&[u8],pin:&str,heads:&[String])->io::Result<MergeReport>{
    merge_selection_with_policy(destination,destination_password,source,source_password,pin,heads,None)
}
pub fn merge_selection_trusted(destination:&Path,destination_password:&[u8],source:&Path,source_password:&[u8],pin:&str,heads:&[String],policy:&crate::trust::TrustStore)->io::Result<MergeReport>{
    merge_selection_with_policy(destination,destination_password,source,source_password,pin,heads,Some(policy))
}
fn merge_selection_with_policy(destination:&Path,destination_password:&[u8],source:&Path,source_password:&[u8],pin:&str,heads:&[String],policy:Option<&crate::trust::TrustStore>)->io::Result<MergeReport>{
    let destination=existing_path(destination)?;
    let source=existing_path(source)?;
    if destination==source{return Err(invalid("source and destination must be distinct"));}
    let _lock=WriterLock::acquire(&destination)?;
    let original=read_envelope(&destination)?;
    let base=backup::open(&original,destination_password)?;
    let current=parse(&base)?;
    let previous=validate(&current,base.len())?;
    let ciphertext=read_envelope(&source)?;
    let plain=backup::open(&ciphertext,source_password)?;
    let snapshot=parse(&plain)?;validate(&snapshot,plain.len())?;
    let selected=select(&snapshot,heads)?;
    check_selection_approval(&describe_selection(&selected,heads,&ciphertext)?,pin)?;
    if let Some(policy)=policy{require_trusted(&selected,policy)?;}
    let (candidate,added_objects,added_revisions)=union_payload(&base,&current,&selected)?;
    let changed=added_objects!=0||added_revisions!=0;
    let library=if changed{commit_candidate(&destination,&original,&candidate,destination_password)?}else{previous};
    Ok(MergeReport{added_objects,added_revisions,changed,library})
}
pub fn selection_plan_interactive(source:&Path,heads:&[String])->io::Result<SelectionReport>{
    let password=Zeroizing::new(rpassword::prompt_password("Source vault passphrase: ")?);
    selection_plan(source,password.as_bytes(),heads)
}
pub fn export_selection_interactive(source:&Path,output:&Path,pin:&str,heads:&[String])->io::Result<SelectionReport>{
    let password=Zeroizing::new(rpassword::prompt_password("Source vault passphrase: ")?);
    let new=Zeroizing::new(rpassword::prompt_password("Share vault passphrase: ")?);
    let confirm=Zeroizing::new(rpassword::prompt_password("Confirm share passphrase: ")?);
    if *new!=*confirm{return Err(invalid("passphrases differ"));}
    export_selection(source,password.as_bytes(),output,new.as_bytes(),pin,heads)
}
pub fn merge_selection_interactive(destination:&Path,source:&Path,pin:&str,heads:&[String])->io::Result<MergeReport>{
    let first=Zeroizing::new(rpassword::prompt_password("Destination vault passphrase: ")?);
    let second=Zeroizing::new(rpassword::prompt_password("Source vault passphrase: ")?);
    merge_selection(destination,first.as_bytes(),source,second.as_bytes(),pin,heads)
}

/// Strict policy loading for a sensitive import: a missing policy is an
/// error, and unbounded or nonregular input is rejected before deserialization.
pub fn merge_selection_trusted_interactive(destination:&Path,source:&Path,policy_path:&Path,pin:&str,heads:&[String])->io::Result<MergeReport>{
    if !fs::symlink_metadata(policy_path)?.is_file(){return Err(invalid("trust policy must be a regular file"));}
    let mut bytes=Vec::new();
    fs::File::open(policy_path)?.take(1024*1024+1).read_to_end(&mut bytes)?;
    if bytes.len()>1024*1024{return Err(invalid("trust policy too large"));}
    let policy:crate::trust::TrustStore=serde_json::from_slice(&bytes).map_err(io::Error::other)?;
    let first=Zeroizing::new(rpassword::prompt_password("Destination vault passphrase: ")?);
    let second=Zeroizing::new(rpassword::prompt_password("Source vault passphrase: ")?);
    merge_selection_trusted(destination,first.as_bytes(),source,second.as_bytes(),pin,heads,&policy)
}

/// Attachment chunks and manifest are created in memory in the existing
/// nexus-chunks-v1 format. All data enters the vault in one transaction.
pub fn publish_attachment(path:&Path,password:&[u8],key:&ed25519_dalek::SigningKey,title:&str,parents:Vec<String>,data:&[u8])->io::Result<PublicationReport>{
    if data.len()>32*1024*1024{return Err(invalid("attachment exceeds 32 MiB limit"));}
    Publication{title:title.into(),text:"attachment".into(),parents:parents.clone(),sources:vec![]}.validate()?;
    let path=existing_path(path)?;
    let _lock=WriterLock::acquire(&path)?;
    let original=read_envelope(&path)?;
    let plain=backup::open(&original,password)?;
    let snapshot=parse(&plain)?;
    let previous=validate(&snapshot,plain.len())?;
    for id in &parents{
        if !snapshot.revisions.contains_key(id.as_str()){return Err(invalid("missing attachment parent"));}
    }
    let chunks:Vec<String>=data.chunks(crate::chunks::CHUNK_BYTES).map(|chunk|blake3::hash(chunk).to_hex().to_string()).collect();
    let manifest=Manifest{format:"nexus-chunks-v1".into(),length:data.len() as u64,digest:blake3::hash(data).to_hex().to_string(),chunks};
    let manifest_bytes=Zeroizing::new(serde_json::to_vec(&manifest).map_err(io::Error::other)?);
    let object_id=blake3::hash(&manifest_bytes).to_hex().to_string();
    let signed=SignedRevision::sign(crate::knowledge::Revision{title:title.into(),object:object_id.clone(),parents,sources:vec![crate::attachments::MARKER.into()]},key);
    let revision_id=signed.id();let author_fingerprint=crate::identity::fingerprint(&signed.author);
    if snapshot.revisions.contains_key(revision_id.as_str()){
        return Ok(PublicationReport{revision_id,object_id,author_fingerprint,changed:false,library:previous});
    }
    let revision=Zeroizing::new(serde_json::to_vec(&signed).map_err(io::Error::other)?);
    let mut additions=Snapshot{objects:BTreeMap::new(),revisions:BTreeMap::new()};
    for (id,chunk) in manifest.chunks.iter().zip(data.chunks(crate::chunks::CHUNK_BYTES)){
        if let Some(old)=additions.objects.insert(id.as_str(),chunk){
            if old!=chunk{return Err(invalid("attachment chunk collision"));}
        }
    }
    if let Some(old)=additions.objects.insert(object_id.as_str(),manifest_bytes.as_slice()){
        if old!=manifest_bytes.as_slice(){return Err(invalid("attachment manifest collision"));}
    }
    additions.revisions.insert(revision_id.as_str(),revision.as_slice());
    let (candidate,_,_)=union_payload(&plain,&snapshot,&additions)?;
    let library=commit_candidate(&path,&original,&candidate,password)?;
    Ok(PublicationReport{revision_id,object_id,author_fingerprint,changed:true,library})
}

/// Explicit plaintext export of one validated attachment. No overwrite.
pub fn extract_attachment(path:&Path,password:&[u8],id:&str,output:&Path)->io::Result<u64>{
    if !valid_id(id){return Err(invalid("invalid revision ID"));}
    let target=new_path(output)?;
    let session=ReadSession::open(path,password)?;
    let snapshot=parse(&session.payload)?;
    let r:SignedRevision=serde_json::from_slice(snapshot.revisions.get(id).ok_or_else(||invalid("revision not found"))?).map_err(io::Error::other)?;
    if !crate::attachments::is_attachment(&r.revision){return Err(invalid("not an attachment revision"));}
    let m:Manifest=serde_json::from_slice(snapshot.objects.get(r.revision.object.as_str()).ok_or_else(||invalid("missing manifest"))?).map_err(io::Error::other)?;
    let mut file=tempfile::NamedTempFile::new_in(parent(&target))?;
    for chunk in m.chunks{
        file.write_all(snapshot.objects.get(chunk.as_str()).ok_or_else(||invalid("missing chunk"))?)?;
    }
    file.as_file().sync_all()?;
    file.persist_noclobber(&target).map_err(|e|e.error)?;
    Ok(m.length)
}

/// Password rotation creates an independently authenticated copy; never
/// replace the original or any existing output.
pub fn rekey_copy(path:&Path,password:&[u8],output:&Path,new_password:&[u8])->io::Result<Report>{
    let target=new_path(output)?;
    let session=ReadSession::open(path,password)?;
    let ciphertext=backup::seal(&session.payload,new_password)?;
    if backup::open(&ciphertext,new_password)?.as_slice()!=session.payload.as_slice(){
        return Err(invalid("rotated vault verification failed"));
    }
    let mut file=tempfile::NamedTempFile::new_in(parent(&target))?;
    file.write_all(&ciphertext)?;file.as_file().sync_all()?;
    file.persist_noclobber(&target).map_err(|e|e.error)?;
    Ok(session.report)
}

/// Independently retained reference snapshots permit loss/rollback detection.
/// They are not a trusted monotonic counter and must be stored separately.
#[derive(Debug,Serialize)]
pub struct CheckpointReport{
    pub ciphertext_blake3:String,
    pub library:Report,
}
fn authenticated_checkpoint(ciphertext:&[u8],password:&[u8])->io::Result<CheckpointReport>{
    let plain=backup::open(ciphertext,password)?;
    let report=validate(&parse(&plain)?,plain.len())?;
    Ok(CheckpointReport{ciphertext_blake3:blake3::hash(ciphertext).to_hex().to_string(),library:report})
}
fn copy_verified_ciphertext(source:&Path,password:&[u8],output:&Path,expected:Option<&str>)->io::Result<CheckpointReport>{
    let target=new_path(output)?;
    let ciphertext=read_envelope(source)?;
    let report=authenticated_checkpoint(&ciphertext,password)?;
    if let Some(pin)=expected{
        if !valid_id(pin)||report.ciphertext_blake3!=pin{return Err(invalid("checkpoint fingerprint mismatch"));}
    }
    let mut tmp=tempfile::NamedTempFile::new_in(parent(&target))?;
    tmp.write_all(&ciphertext)?;tmp.as_file().sync_all()?;
    // Read back the staged encrypted file, without a plaintext disk copy.
    if read_envelope(tmp.path())?!=ciphertext{return Err(invalid("checkpoint write verification failed"));}
    tmp.persist_noclobber(&target).map_err(|e|e.error)?;
    Ok(report)
}
pub fn checkpoint(source:&Path,password:&[u8],output:&Path)->io::Result<CheckpointReport>{
    copy_verified_ciphertext(source,password,output,None)
}
pub fn recover(checkpoint:&Path,password:&[u8],output:&Path,expected:&str)->io::Result<CheckpointReport>{
    copy_verified_ciphertext(checkpoint,password,output,Some(expected))
}
#[derive(Debug,Serialize)]
pub struct ContinuityReport{
    pub reference_ciphertext_blake3:String,
    pub current_ciphertext_blake3:String,
    pub missing_objects:usize,pub missing_revisions:usize,
    pub added_objects:usize,pub added_revisions:usize,
    pub preserves_reference:bool,
    pub same_history:bool,
    pub reference:Report,pub current:Report,
}
fn compare_records(reference:&Entries<'_>,current:&Entries<'_>)->io::Result<(usize,usize)>{
    let mut missing=0;
    for (&id,&data) in reference{
        match current.get(id){
            None=>missing+=1,
            Some(&other) if other!=data=>return Err(invalid("conflicting immutable content")),
            Some(_)=>{},
        }
    }
    let added=current.keys().filter(|id|!reference.contains_key(**id)).count();
    Ok((missing,added))
}
pub fn continuity(current:&Path,current_password:&[u8],reference:&Path,reference_password:&[u8],expected:&str)->io::Result<ContinuityReport>{
    let rc=read_envelope(reference)?;
    let reference_ciphertext_blake3=blake3::hash(&rc).to_hex().to_string();
    if !valid_id(expected)||reference_ciphertext_blake3!=expected{return Err(invalid("checkpoint fingerprint mismatch"));}
    let rp=backup::open(&rc,reference_password)?;
    let rs=parse(&rp)?;
    let reference=validate(&rs,rp.len())?;
    let cc=read_envelope(current)?;
    let current_ciphertext_blake3=blake3::hash(&cc).to_hex().to_string();
    let cp=backup::open(&cc,current_password)?;
    let cs=parse(&cp)?;
    let current=validate(&cs,cp.len())?;
    let (missing_objects,added_objects)=compare_records(&rs.objects,&cs.objects)?;
    let (missing_revisions,added_revisions)=compare_records(&rs.revisions,&cs.revisions)?;
    let preserves_reference=missing_objects==0&&missing_revisions==0;
    Ok(ContinuityReport{reference_ciphertext_blake3,current_ciphertext_blake3,missing_objects,missing_revisions,
        added_objects,added_revisions,preserves_reference,
        same_history:preserves_reference&&added_objects==0&&added_revisions==0,reference,current})
}
pub fn checkpoint_interactive(source:&Path,output:&Path)->io::Result<CheckpointReport>{
    let password=Zeroizing::new(rpassword::prompt_password("Library vault passphrase: ")?);
    checkpoint(source,password.as_bytes(),output)
}
pub fn recover_interactive(source:&Path,output:&Path,pin:&str)->io::Result<CheckpointReport>{
    let password=Zeroizing::new(rpassword::prompt_password("Checkpoint passphrase: ")?);
    recover(source,password.as_bytes(),output,pin)
}
pub fn continuity_interactive(current:&Path,reference:&Path,pin:&str)->io::Result<ContinuityReport>{
    let first=Zeroizing::new(rpassword::prompt_password("Current vault passphrase: ")?);
    let second=Zeroizing::new(rpassword::prompt_password("Reference checkpoint passphrase: ")?);
    continuity(current,first.as_bytes(),reference,second.as_bytes(),pin)
}

pub fn attachment_interactive(path:&Path,key_path:&Path,input:&Path,title:&str,parents:Vec<String>)->io::Result<PublicationReport>{
    if !fs::symlink_metadata(input)?.is_file(){return Err(invalid("attachment must be a regular file"));}
    let mut data=Zeroizing::new(Vec::new());
    fs::File::open(input)?.take(32*1024*1024+1).read_to_end(&mut *data)?;
    if data.len()>32*1024*1024{return Err(invalid("attachment exceeds 32 MiB limit"));}
    let password=Zeroizing::new(rpassword::prompt_password("Library vault passphrase: ")?);
    let key=crate::keyvault::load_interactive(key_path)?;
    publish_attachment(path,password.as_bytes(),&key,title,parents,&data)
}
pub fn merge_interactive(destination:&Path,source:&Path)->io::Result<MergeReport>{
    let first=Zeroizing::new(rpassword::prompt_password("Destination vault passphrase: ")?);
    let second=Zeroizing::new(rpassword::prompt_password("Source vault passphrase: ")?);
    merge(destination,first.as_bytes(),source,second.as_bytes())
}
pub fn rekey_interactive(path:&Path,output:&Path)->io::Result<Report>{
    let old=Zeroizing::new(rpassword::prompt_password("Current vault passphrase: ")?);
    let new=Zeroizing::new(rpassword::prompt_password("New vault passphrase: ")?);
    let confirm=Zeroizing::new(rpassword::prompt_password("Confirm new passphrase: ")?);
    if *new!=*confirm{return Err(invalid("passphrases differ"));}
    rekey_copy(path,old.as_bytes(),output,new.as_bytes())
}

pub fn publish_interactive(path:&Path,key_path:&Path,input:&Path)->io::Result<PublicationReport>{
    if !fs::symlink_metadata(input)?.is_file(){return Err(invalid("publication input must be a regular file"));}
    let mut bytes=Zeroizing::new(Vec::new());
    fs::File::open(input)?.take(MAX_PUBLICATION as u64+1).read_to_end(&mut *bytes)?;
    if bytes.len()>MAX_PUBLICATION{return Err(invalid("publication input too large"));}
    let request:Publication=serde_json::from_slice(&bytes).map_err(|_|invalid("invalid publication JSON"))?;
    request.validate()?;
    let password=Zeroizing::new(rpassword::prompt_password("Library vault passphrase: ")?);
    let key=crate::keyvault::load_interactive(key_path)?;
    publish(path,password.as_bytes(),&key,&request)
}

pub fn restore(path:&Path,target:&Path,password:&[u8])->io::Result<Report>{
    let target=new_path(target)?;
    let payload=backup::open(&read_envelope(path)?,password)?;
    let snapshot=parse(&payload)?;
    let report=validate(&snapshot,payload.len())?;
    // Exclusive reservation; never rename over an existing empty directory.
    let mut builder=fs::DirBuilder::new();
    #[cfg(unix)] { use std::os::unix::fs::DirBuilderExt;builder.mode(0o700); }
    builder.create(&target)?;
    let result=(||->io::Result<()>{
        let objects=target.join("objects");let revisions=target.join("revisions");
        builder.create(&objects)?;builder.create(&revisions)?;
        for (root,entries) in [(&objects,&snapshot.objects),(&revisions,&snapshot.revisions)]{
            for (&id,&bytes) in entries{
                if put(root,bytes)?!=id{return Err(invalid("restored ID mismatch"));}
            }
        }
        let h=History{objects,revisions};
        let audit=crate::audit::inspect(&h)?;
        if !audit.issues.is_empty()||audit.objects!=report.objects||audit.revisions!=report.revisions{
            return Err(invalid("restored library audit failed"));
        }
        Ok(())
    })();
    if let Err(e)=result{let _=fs::remove_dir_all(&target);return Err(e);}
    Ok(report)
}
pub fn interactive(action:&str,source:&Path,target:Option<&Path>)->io::Result<Report>{
    let password=Zeroizing::new(rpassword::prompt_password("Library vault passphrase: ")?);
    match action{
        "create"=>{
            let confirm=Zeroizing::new(rpassword::prompt_password("Confirm passphrase: ")?);
            if *password!=*confirm{return Err(invalid("passphrases differ"));}
            create(source,target.ok_or_else(||invalid("missing vault output"))?,password.as_bytes())
        },
        "verify"=>verify(source,password.as_bytes()),
        "restore"=>restore(source,target.ok_or_else(||invalid("missing restore output"))?,password.as_bytes()),
        _=>Err(invalid("unknown library vault action")),
    }
}

#[cfg(test)]
mod tests{
    use super::*;
    use crate::{knowledge::Revision,attachments};
    use ed25519_dalek::SigningKey;
    const PASS:&[u8]=b"fixture library vault password";
    fn library(root:&Path)->History{
        let h=History{objects:root.join("objects"),revisions:root.join("revisions")};
        fs::create_dir_all(&h.objects).unwrap();fs::create_dir_all(&h.revisions).unwrap();h
    }
    fn publish(h:&History,key:&SigningKey,text:&str,parents:Vec<String>)->String{
        let object=put(&h.objects,text.as_bytes()).unwrap();
        h.append(&SignedRevision::sign(Revision{title:text.into(),object,parents,sources:vec!["https://example.org/evidence".into()]},key)).unwrap()
    }
    #[test]
    fn exact_history_attachment_and_orphan_roundtrip(){
        let t=tempfile::tempdir().unwrap();let root=t.path().join("library");let h=library(&root);
        let key=SigningKey::from_bytes(&[33;32]);let first=publish(&h,&key,"private science marker",vec![]);
        let file=t.path().join("file");fs::write(&file,b"attachment bytes").unwrap();
        let second=attachments::publish(&h,&key,"attachment".into(),&file,vec![first.clone()]).unwrap();
        let orphan=put(&h.objects,b"orphan bytes").unwrap();
        let vault=t.path().join("vault.nxl");let destination=t.path().join("restored");
        let report=create(&root,&vault,PASS).unwrap();
        assert_eq!(report.revisions,2);assert_eq!(report.attachment_revisions,1);
        assert_eq!(verify(&vault,PASS).unwrap(),report);
        let before=fs::read(&vault).unwrap();
        let session=ReadSession::open(&vault,PASS).unwrap();
        assert_eq!(session.report(),&report);
        let page=session.browse(0,1).unwrap();assert_eq!(page.total,2);assert_eq!(page.entries.len(),1);
        assert_eq!(session.browse(1,1).unwrap().entries.len(),1);
        assert!(session.browse(0,101).is_err());
        let document=session.read(&first).unwrap();
        assert_eq!(document.text.as_deref(),Some("private science marker"));
        assert_eq!(document.sources,vec!["https://example.org/evidence"]);
        let document=session.read(&second).unwrap();
        assert_eq!(document.kind,"attachment");assert_eq!(document.bytes,16);
        assert_eq!(document.parents,vec![first.clone()]);
        assert!(session.read("../private").is_err());
        let actual=session.search("science",10).unwrap();
        let ordinary=crate::search::search(&h,"science",10).unwrap();
        assert_eq!(serde_json::to_value(actual).unwrap(),serde_json::to_value(ordinary).unwrap());
        assert!(session.search("not-found-zz",10).unwrap().is_empty());
        assert!(session.search("science",0).is_err());
        assert_eq!(fs::read(&vault).unwrap(),before);
        assert!(!destination.exists());
        assert!(!fs::read(&vault).unwrap().windows(22).any(|w|w==b"private science marker"));
        assert!(create(&root,&vault,PASS).is_err());
        assert_eq!(restore(&vault,&destination,PASS).unwrap(),report);
        let restored=root_history(&destination).unwrap();
        assert_eq!(get(&restored.revisions,&first).unwrap(),get(&h.revisions,&first).unwrap());
        assert_eq!(get(&restored.revisions,&second).unwrap(),get(&h.revisions,&second).unwrap());
        assert_eq!(get(&restored.objects,&orphan).unwrap(),b"orphan bytes");
        assert!(restored.ancestors(&second).unwrap().contains(&first));
        assert!(restore(&vault,&destination,PASS).is_err());
        let output=t.path().join("extracted");attachments::extract(&restored,&second,&output).unwrap();
        assert_eq!(fs::read(output).unwrap(),b"attachment bytes");
    }
    #[test]
    fn invalid_history_and_ciphertext_never_restore(){
        let t=tempfile::tempdir().unwrap();let root=t.path().join("library");let h=library(&root);
        let key=SigningKey::from_bytes(&[34;32]);let first=publish(&h,&key,"first",vec![]);
        let second=publish(&h,&key,"second",vec![first.clone()]);
        let vault=t.path().join("vault");create(&root,&vault,PASS).unwrap();
        assert!(ReadSession::open(&vault,b"wrong password fixture").is_err());
        let dest=t.path().join("dest");assert!(restore(&vault,&dest,b"wrong password fixture").is_err());assert!(!dest.exists());
        let mut data=fs::read(&vault).unwrap();let last=data.len()-1;data[last]^=1;fs::write(&vault,data).unwrap();
        assert!(ReadSession::open(&vault,PASS).is_err());
        assert!(restore(&vault,&dest,PASS).is_err());assert!(!dest.exists());
        fs::remove_file(h.revisions.join(first)).unwrap();
        assert!(h.read(&second).is_ok());
        let bad=t.path().join("bad");assert!(create(&root,&bad,PASS).is_err());assert!(!bad.exists());
    }
    #[test]
    fn rejects_duplicate_trailing_and_corrupt_entries(){
        let bytes=b"data";let id=blake3::hash(bytes).to_hex().to_string();
        let mut data=MAGIC.to_vec();data.extend(2u32.to_be_bytes());
        for _ in 0..2{data.push(0);data.extend(id.as_bytes());data.extend(4u32.to_be_bytes());data.extend(bytes);}
        assert!(parse(&data).is_err());
        data[8..12].copy_from_slice(&1u32.to_be_bytes());assert!(parse(&data).is_err());
        data.truncate(12+69+4);assert!(parse(&data).is_ok());
        let last=data.len()-1;data[last]^=1;assert!(parse(&data).is_err());
    }

    #[test]
    fn publish_preserves_history_and_rejects_invalid_writes(){
        let t=tempfile::tempdir().unwrap();let root=t.path().join("library");let h=library(&root);
        let key=SigningKey::from_bytes(&[37;32]);
        let first=publish(&h,&key,"original evidence",vec![]);
        let old_revision=get(&h.revisions,&first).unwrap();
        let vault=t.path().join("private.nxl");
        create(&root,&vault,PASS).unwrap();
        let previous=fs::read(&vault).unwrap();
        let request=Publication{title:"Éducation".into(),text:"New private evidence 水".into(),
            parents:vec![first.clone()],sources:vec!["https://example.org/research".into()]};
        {
            let _lock=WriterLock::acquire(&vault).unwrap();
            assert!(super::publish(&vault,PASS,&key,&request).is_err());
            assert_eq!(fs::read(&vault).unwrap(),previous);
        }
        let missing=Publication{title:"Missing parent".into(),text:"Evidence".into(),
            parents:vec!["f".repeat(64)],sources:vec![]};
        assert!(super::publish(&vault,PASS,&key,&missing).is_err());
        assert_eq!(fs::read(&vault).unwrap(),previous);
        assert!(super::publish(&vault,b"wrong password fixture",&key,&request).is_err());
        assert_eq!(fs::read(&vault).unwrap(),previous);
        let report=super::publish(&vault,PASS,&key,&request).unwrap();
        assert!(report.changed);assert_eq!(report.library.revisions,2);
        let current=fs::read(&vault).unwrap();
        assert_ne!(current,previous);
        assert!(!current.windows(request.text.len()).any(|w|w==request.text.as_bytes()));
        let session=ReadSession::open(&vault,PASS).unwrap();
        let document=session.read(&report.revision_id).unwrap();
        assert_eq!(document.text.as_deref(),Some(request.text.as_str()));
        assert_eq!(document.parents,vec![first.clone()]);
        assert_eq!(document.sources,request.sources);
        assert_eq!(session.search("education",10).unwrap()[0].id,report.revision_id);
        let snapshot=parse(&session.payload).unwrap();
        assert_eq!(*snapshot.revisions.get(first.as_str()).unwrap(),old_revision.as_slice());
        let again=super::publish(&vault,PASS,&key,&request).unwrap();
        assert!(!again.changed);assert_eq!(again.revision_id,report.revision_id);
        assert_eq!(fs::read(&vault).unwrap(),current);
        assert_eq!(crate::list(&h.revisions).unwrap().len(),1);
        assert!(!t.path().join("private.nxl.writer-lock").exists());
        assert_eq!(fs::read_dir(t.path()).unwrap().count(),2);
    }
    #[test]
    fn publication_rejects_invalid_metadata_and_reserved_sources(){
        let mut request=Publication{title:"Title".into(),text:"Text".into(),parents:vec![],sources:vec![]};
        assert!(request.validate().is_ok());
        request.sources.push(crate::attachments::MARKER.into());
        assert!(request.validate().is_err());request.sources.clear();
        request.parents=vec!["a".repeat(64),"a".repeat(64)];
        assert!(request.validate().is_err());
        request.parents.clear();request.text="x".repeat(128*1024+1);
        assert!(request.validate().is_err());
        assert!(serde_json::from_str::<Publication>(r#"{"title":"A","text":"B","unknown":true}"#).is_err());
    }

    #[test]
    fn encrypted_attachment_merge_and_password_rotation(){
        let t=tempfile::tempdir().unwrap();
        let a=t.path().join("a");let b=t.path().join("b");
        let h=library(&a);let other=library(&b);
        let key=SigningKey::from_bytes(&[45;32]);
        let first=publish(&h,&key,"first branch",vec![]);
        let second=publish(&other,&key,"second branch",vec![]);
        let av=t.path().join("a.nxl");let bv=t.path().join("b.nxl");
        let pass2=b"second fixture password 123";
        create(&a,&av,PASS).unwrap();create(&b,&bv,pass2).unwrap();
        let original_b=fs::read(&bv).unwrap();
        let data=vec![123;crate::chunks::CHUNK_BYTES+3];
        let published=publish_attachment(&av,PASS,&key,"Private evidence",vec![first.clone()],&data).unwrap();
        assert!(published.changed);
        assert_eq!(published.library.attachment_revisions,1);
        let after_attachment=fs::read(&av).unwrap();
        let repeated=publish_attachment(&av,PASS,&key,"Private evidence",vec![first.clone()],&data).unwrap();
        assert!(!repeated.changed);assert_eq!(fs::read(&av).unwrap(),after_attachment);
        let output=t.path().join("attachment");
        assert_eq!(extract_attachment(&av,PASS,&published.revision_id,&output).unwrap(),data.len() as u64);
        assert_eq!(fs::read(&output).unwrap(),data);
        assert!(extract_attachment(&av,PASS,&published.revision_id,&output).is_err());
        assert!(extract_attachment(&av,PASS,&first,&t.path().join("not-attachment")).is_err());
        assert!(merge(&av,PASS,&bv,b"wrong source password").is_err());
        assert_eq!(fs::read(&av).unwrap(),after_attachment);
        {
            let _lock=WriterLock::acquire(&av).unwrap();
            assert!(merge(&av,PASS,&bv,pass2).is_err());
        }
        let merged=merge(&av,PASS,&bv,pass2).unwrap();
        assert!(merged.changed);assert_eq!(merged.added_revisions,1);
        assert_eq!(merged.library.revisions,3);
        let after_merge=fs::read(&av).unwrap();
        assert!(!merge(&av,PASS,&bv,pass2).unwrap().changed);
        assert_eq!(fs::read(&av).unwrap(),after_merge);
        assert_eq!(fs::read(&bv).unwrap(),original_b);
        assert!(merge(&av,PASS,&av,PASS).is_err());
        let rotated=t.path().join("rotated.nxl");
        let fresh=b"rotated fixture password 123";
        assert_eq!(rekey_copy(&av,PASS,&rotated,fresh).unwrap(),merged.library);
        assert!(verify(&rotated,PASS).is_err());
        let session=ReadSession::open(&rotated,fresh).unwrap();
        assert_eq!(session.read(&first).unwrap().text.as_deref(),Some("first branch"));
        assert_eq!(session.read(&second).unwrap().text.as_deref(),Some("second branch"));
        assert_eq!(session.read(&published.revision_id).unwrap().bytes,data.len() as u64);
        assert!(rekey_copy(&av,PASS,&rotated,fresh).is_err());
        assert_eq!(fs::read(&av).unwrap(),after_merge);
        assert!(!t.path().join("a.nxl.writer-lock").exists());
    }
    #[test]
    fn union_rejects_conflict_and_oversized_records(){
        let mut base=MAGIC.to_vec();base.extend(1u32.to_be_bytes());
        let data=b"same";let id=blake3::hash(data).to_hex().to_string();
        append_record(&mut base,0,&id,data).unwrap();
        let current=parse(&base).unwrap();
        let incoming=Snapshot{objects:BTreeMap::from([(id.as_str(),b"other".as_slice())]),revisions:BTreeMap::new()};
        assert!(union_payload(&base,&current,&incoming).is_err());
        assert!(append_record(&mut Vec::new(),1,&id,&vec![0;MAX_REVISION+1]).is_err());
    }

    #[test]
    fn selective_share_and_merge_preserve_only_dependency_closure(){
        let t=tempfile::tempdir().unwrap();
        let source=t.path().join("source");let destination=t.path().join("destination");
        let h=library(&source);let d=library(&destination);
        let key=SigningKey::from_bytes(&[48;32]);let other=SigningKey::from_bytes(&[49;32]);
        let root=publish(&h,&key,"public root",vec![]);
        let hidden=publish(&h,&key,"private unrelated branch",vec![]);
        let orphan=put(&h.objects,b"private orphan").unwrap();
        let input=t.path().join("input");fs::write(&input,b"shared evidence").unwrap();
        let leaf=attachments::publish(&h,&other,"selected attachment".into(),&input,vec![root.clone()]).unwrap();
        let local=publish(&d,&other,"local revision",vec![]);
        let sv=t.path().join("source.nxl");let dv=t.path().join("destination.nxl");
        let share=t.path().join("share.nxl");let new=b"share fixture password 123";
        create(&source,&sv,PASS).unwrap();create(&destination,&dv,PASS).unwrap();
        let source_before=fs::read(&sv).unwrap();let dest_before=fs::read(&dv).unwrap();
        let heads=vec![leaf.clone()];
        let plan=selection_plan(&sv,PASS,&heads).unwrap();
        assert_eq!(plan.library.revisions,2);assert_eq!(plan.library.attachment_revisions,1);
        assert_eq!(plan.author_fingerprints.len(),2);assert!(!plan.author_trust_verified);
        let bad="0".repeat(64);
        assert!(export_selection(&sv,PASS,&share,new,&bad,&heads).is_err());assert!(!share.exists());
        assert!(merge_selection(&dv,PASS,&sv,PASS,&bad,&heads).is_err());
        assert_eq!(fs::read(&dv).unwrap(),dest_before);
        assert!(selection_plan(&sv,PASS,&[]).is_err());
        assert!(selection_plan(&sv,PASS,&[leaf.clone(),leaf.clone()]).is_err());
        assert!(selection_plan(&sv,PASS,&[bad]).is_err());
        assert_eq!(plan.included_revisions.len(),2);
        assert!(plan.included_revisions.contains(&root));
        assert!(plan.included_revisions.contains(&leaf));
        assert!(!plan.included_revisions.contains(&hidden));
        assert!(export_selection(&sv,PASS,&share,new,&plan.source_ciphertext_blake3,&heads).is_err());
        assert!(export_selection(&sv,PASS,&share,new,&plan.selection_approval_blake3,&[hidden.clone()]).is_err());
        assert!(!share.exists());
        assert!(merge_selection(&dv,PASS,&sv,PASS,&plan.selection_approval_blake3,&[hidden.clone()]).is_err());
        assert_eq!(fs::read(&dv).unwrap(),dest_before);
        let exported=export_selection(&sv,PASS,&share,new,&plan.selection_approval_blake3,&heads).unwrap();
        assert_eq!(exported.library,plan.library);
        let session=ReadSession::open(&share,new).unwrap();
        assert!(session.read(&root).is_ok());assert!(session.read(&leaf).is_ok());
        assert!(session.read(&hidden).is_err());
        assert!(!parse(&session.payload).unwrap().objects.contains_key(orphan.as_str()));
        let out=t.path().join("extracted");
        extract_attachment(&share,new,&leaf,&out).unwrap();
        assert_eq!(fs::read(&out).unwrap(),b"shared evidence");
        let mut policy=crate::trust::TrustStore::default();
        assert!(merge_selection_trusted(&dv,PASS,&sv,PASS,&plan.selection_approval_blake3,&heads,&policy).is_err());
        let a=crate::identity::fingerprint(&key.verifying_key().to_bytes());
        let b=crate::identity::fingerprint(&other.verifying_key().to_bytes());
        policy.set(&b,crate::trust::Status::Trusted).unwrap();
        // Even a trusted leaf must not bypass a blocked or unknown ancestor.
        assert!(merge_selection_trusted(&dv,PASS,&sv,PASS,&plan.selection_approval_blake3,&heads,&policy).is_err());
        policy.set(&a,crate::trust::Status::Blocked).unwrap();
        assert!(merge_selection_trusted(&dv,PASS,&sv,PASS,&plan.selection_approval_blake3,&heads,&policy).is_err());
        assert_eq!(fs::read(&dv).unwrap(),dest_before);
        policy.set(&a,crate::trust::Status::Trusted).unwrap();
        let merged=merge_selection_trusted(&dv,PASS,&sv,PASS,&plan.selection_approval_blake3,&heads,&policy).unwrap();
        assert_eq!(merged.added_revisions,2);assert_eq!(merged.library.revisions,3);
        let after=fs::read(&dv).unwrap();
        let result=ReadSession::open(&dv,PASS).unwrap();
        assert!(result.read(&local).is_ok());assert!(result.read(&root).is_ok());assert!(result.read(&leaf).is_ok());
        assert!(result.read(&hidden).is_err());
        assert!(!parse(&result.payload).unwrap().objects.contains_key(orphan.as_str()));
        assert!(!merge_selection(&dv,PASS,&sv,PASS,&plan.selection_approval_blake3,&heads).unwrap().changed);
        assert_eq!(fs::read(&dv).unwrap(),after);
        assert_eq!(fs::read(&sv).unwrap(),source_before);
    }

    #[test]
    fn checkpoints_detect_history_loss_and_recover_without_plaintext(){
        let t=tempfile::tempdir().unwrap();
        let root=t.path().join("library");let h=library(&root);
        let key=SigningKey::from_bytes(&[51;32]);
        let first=publish(&h,&key,"reference evidence",vec![]);
        let vault=t.path().join("vault.nxl");create(&root,&vault,PASS).unwrap();
        let old=t.path().join("old.nxl");let initial=checkpoint(&vault,PASS,&old).unwrap();
        assert_eq!(fs::read(&old).unwrap(),fs::read(&vault).unwrap());
        assert!(checkpoint(&vault,PASS,&old).is_err());
        let request=Publication{title:"Second revision".into(),text:"new evidence".into(),parents:vec![first],sources:vec![]};
        let added=super::publish(&vault,PASS,&key,&request).unwrap();
        let newer=t.path().join("newer.nxl");let latest=checkpoint(&vault,PASS,&newer).unwrap();
        let grown=continuity(&vault,PASS,&old,PASS,&initial.ciphertext_blake3).unwrap();
        assert!(grown.preserves_reference);assert!(!grown.same_history);assert_eq!(grown.added_revisions,1);
        let rollback=continuity(&old,PASS,&newer,PASS,&latest.ciphertext_blake3).unwrap();
        assert!(!rollback.preserves_reference);assert_eq!(rollback.missing_revisions,1);
        assert!(continuity(&old,PASS,&newer,PASS,&initial.ciphertext_blake3).is_err());
        let recovered=t.path().join("recovered.nxl");
        assert!(recover(&newer,PASS,&recovered,&initial.ciphertext_blake3).is_err());
        assert!(!recovered.exists());
        assert!(recover(&newer,b"wrong checkpoint password",&recovered,&latest.ciphertext_blake3).is_err());
        assert!(!recovered.exists());
        recover(&newer,PASS,&recovered,&latest.ciphertext_blake3).unwrap();
        assert_eq!(fs::read(&recovered).unwrap(),fs::read(&newer).unwrap());
        assert!(recover(&newer,PASS,&recovered,&latest.ciphertext_blake3).is_err());
        assert!(ReadSession::open(&recovered,PASS).unwrap().read(&added.revision_id).is_ok());
        assert!(continuity(&recovered,PASS,&newer,PASS,&latest.ciphertext_blake3).unwrap().same_history);
        let mut damaged=fs::read(&newer).unwrap();let last=damaged.len()-1;damaged[last]^=1;
        fs::write(&newer,damaged).unwrap();
        assert!(recover(&newer,PASS,&t.path().join("bad.nxl"),&latest.ciphertext_blake3).is_err());
        assert!(!t.path().join("bad.nxl").exists());
    }
}

#[cfg(test)]
mod private_truth_tests{
    use super::*;
    use crate::{history::History,knowledge::{Revision,SignedRevision}};
    use ed25519_dalek::SigningKey;
    #[test]
    fn private_graph_and_literal_quote(){
        let tmp=tempfile::tempdir().unwrap();
        let root=tmp.path().join("library");
        let h=History{objects:root.join("objects"),revisions:root.join("revisions")};
        let key=SigningKey::from_bytes(&[17;32]);
        let add=|text:&str,parents:Vec<String>|{
            let object=crate::put(&h.objects,text.as_bytes()).unwrap();
            h.append(&SignedRevision::sign(Revision{title:"Evidence".into(),object,parents,sources:vec![]},&key)).unwrap()
        };
        let a=add("Échantillon : 24 élèves.",vec![]);
        let b=add("Échantillon : 42 élèves.",vec![a.clone()]);
        let c=add("Third",vec![a.clone(),b.clone()]);
        let scoped_a=add("Count: 24\nStudy: cohort A\nDistance: 1 km\nDate: 2026-01-01\nMass: 1 ± 0.1 kg",vec![]);
        let scoped_b=add("Count: 42\nStudy: cohort A\nDistance: 1000 m\nDate: 2026-01-01/2026-01-01\nMass: 1050 +/- 50 g",vec![scoped_a.clone()]);
        let scoped_c=add("Count: 42\nStudy: cohort B\nDistance: 1000 m\nDate: 2026-01-02",vec![scoped_a.clone()]);
        let path=tmp.path().join("private.nxl");
        let password=b"fixture private truth password";
        create(&root,&path,password).unwrap();
        let session=ReadSession::open(&path,password).unwrap();
        let p=session.provenance(&c).unwrap();
        assert_eq!(p.ancestor_count,2);assert_eq!(p.authors[0].revisions,3);
        assert!(p.signature_verified);assert!(!p.factual_truth_verified);
        assert!(p.revision.text.is_none());
        assert_eq!(session.provenance(&a).unwrap().children_total,2);
        let q=session.quote(&a,"24 élèves").unwrap();
        assert!(q.exact_match);assert_eq!(q.context.as_deref(),Some("Échantillon : 24 élèves."));
        assert!(!q.factual_truth_verified);
        assert!(!session.quote(&a,"42 élèves").unwrap().exact_match);
        assert!(session.quote(&a,"").is_err());
        let comparison=session.compare(&a,&b).unwrap();
        assert!(comparison.direct_child);assert!(!comparison.same_content);
        let changes=comparison.diff.unwrap();
        assert_eq!((changes.removed,changes.added),(1,1));
        assert!(!comparison.factual_contradiction_assessed);
        assert!(session.compare(&a,&a).unwrap().same_revision);
        assert!(session.compare(&b,&a).unwrap().direct_parent);
        assert!(session.compare(&a,&"0".repeat(64)).is_err());
        let field=session.compare_field(&a,&b,"Échantillon").unwrap();
        assert_eq!(field.verdict,"potential_discrepancy");
        assert_eq!(field.before.value.as_deref(),Some("24 élèves."));
        assert_eq!(field.after.value.as_deref(),Some("42 élèves."));
        assert_eq!(field.before.line,Some(1));
        assert!(!field.semantic_contradiction_assessed);
        assert_eq!(session.compare_field(&a,&a,"Échantillon").unwrap().verdict,"literal_agreement");
        assert_eq!(session.compare_field(&a,&c,"Échantillon").unwrap().verdict,"inconclusive");
        assert!(session.compare_field(&a,&b,"invalid:label").is_err());
        let aligned=session.compare_field_scoped(&scoped_a,&scoped_b,"Count",Some("Study")).unwrap();
        assert_eq!(aligned.verdict,"numeric_discrepancy");
        assert_eq!(aligned.context.unwrap().status,"matching");
        let mismatched=session.compare_field_scoped(&scoped_a,&scoped_c,"Count",Some("Study")).unwrap();
        assert_eq!(mismatched.verdict,"context_mismatch");
        assert_eq!(mismatched.context.unwrap().after.value.as_deref(),Some("cohort B"));
        assert_eq!(session.compare_field_scoped(&scoped_a,&scoped_b,"Count",Some("Missing")).unwrap().verdict,"context_unavailable");
        assert_eq!(session.compare_field_scoped(&scoped_a,&scoped_a,"Count",Some("Study")).unwrap().verdict,"numeric_agreement");
        assert!(session.compare_field_scoped(&scoped_a,&scoped_b,"Count",Some("Count")).is_err());
        let units=session.compare_field_scoped(&scoped_a,&scoped_b,"Distance",Some("Study")).unwrap();
        assert_eq!(units.verdict,"numeric_agreement");
        assert_eq!(units.measurement.unwrap().before_normalized,"1000");
        let gated=session.compare_field_scoped(&scoped_a,&scoped_c,"Distance",Some("Study")).unwrap();
        assert_eq!(gated.verdict,"context_mismatch");assert!(gated.measurement.is_none());
        let dates=session.compare_field_scoped(&scoped_a,&scoped_b,"Date",Some("Study")).unwrap();
        assert_eq!(dates.verdict,"temporal_agreement");
        assert_eq!(dates.temporal.unwrap().before_start,"2026-01-01");
        assert_eq!(session.compare_field_scoped(&scoped_a,&scoped_b,"Count",Some("Date")).unwrap().verdict,"numeric_discrepancy");
        assert_eq!(session.compare_field_scoped(&scoped_a,&scoped_c,"Count",Some("Date")).unwrap().verdict,"context_mismatch");
        assert_eq!(session.compare_field(&scoped_a,&scoped_c,"Date").unwrap().verdict,"temporal_disjoint");
        assert!(session.compare_field_scoped(&scoped_a,&scoped_c,"Date",Some("Study")).unwrap().temporal.is_none());
        let uncertain=session.compare_field_scoped(&scoped_a,&scoped_b,"Mass",Some("Study")).unwrap();
        assert_eq!(uncertain.verdict,"uncertainty_overlap");
        let intervals=uncertain.uncertainty.unwrap();
        assert_eq!(intervals.before_low,"900");assert_eq!(intervals.after_high,"1100");
        let gated=session.compare_field_scoped(&scoped_a,&scoped_b,"Mass",Some("Missing")).unwrap();
        assert_eq!(gated.verdict,"context_unavailable");assert!(gated.uncertainty.is_none());
    }

    #[test]
    fn bounded_line_diff_exact_endings_and_counts(){
        let d=line_diff("a\nb\nc\n","a\nB\nc\nlast").unwrap();
        assert_eq!((d.removed,d.added),(1,2));
        assert_eq!(d.changes[0].text,"b\n");
        assert_eq!(d.changes[1].text,"B\n");
        assert_eq!(d.changes[2].line,4);
        assert_eq!(line_diff("a\n","a").unwrap().removed,1);
        assert_eq!(line_diff("","").unwrap().added,0);
        assert!(line_diff(&"x\n".repeat(1001),"").is_none());
        let d=line_diff(&"a\n".repeat(300),&"b\n".repeat(300)).unwrap();
        assert_eq!(d.changes.len(),200);assert_eq!(d.omitted_changes,400);
        assert!(line_diff("",&"é".repeat(600)).unwrap().changes[0].truncated);
    }

    #[test]
    fn field_evidence_rejects_ambiguity_and_bounds(){
        let check=|body: &str|field_evidence("id","author".into(),Some(body),"Count");
        let one=check("Other: 1\n Count : 24\r\n");
        assert_eq!(one.status,"unique");assert_eq!(one.line,Some(2));assert_eq!(one.value.as_deref(),Some("24"));
        let duplicate=check("Count: 24\nCount: 24");
        assert_eq!(duplicate.status,"ambiguous");assert_eq!(duplicate.occurrences,2);assert!(duplicate.value.is_none());
        assert_eq!(check("count: 24").status,"missing");
        assert_eq!(check("Count:   ").status,"invalid_value");
        assert_eq!(check("Count: \0").status,"invalid_value");
        assert_eq!(check(&format!("Count: {}","a".repeat(4096))).status,"invalid_value");
        assert_eq!(check(&"a".repeat(128*1024+1)).status,"text_limit");
        assert_eq!(field_evidence("id","author".into(),None,"Count").status,"not_text");
    }

    #[test]
    fn exact_measurements_without_rounding(){
        fn equivalent(a:&str,b:&str){
            let a=measurement(a).unwrap();let b=measurement(b).unwrap();
            assert_eq!(a.dimension,b.dimension);assert_eq!(a.scaled,b.scaled);
        }
        equivalent("1 km","1000 m");
        equivalent("1.250 kg","1250 g");
        equivalent("0.001 g","1 mg");
        equivalent("1.5 h","90 min");
        equivalent("0.001 s","1 ms");
        equivalent("-0.000000001 mm","-0.000000001 mm");
        equivalent("+0.0","-0");
        assert_eq!(display_measurement(measurement("-0.000000001 mm").unwrap().scaled),"-0.000000000001");
        assert_ne!(measurement("1 m").unwrap().dimension,measurement("1 g").unwrap().dimension);
        assert_ne!(measurement("1").unwrap().scaled,measurement("1.000000001").unwrap().scaled);
        for value in ["1,000 m","1e3 m","NaN","1 °C","1 m/s","1kg","1. m","1.1234567890 m","1234567890123456789 m","1 m extra","--1 m"]{
            assert!(measurement(value).is_none(),"{value}");
        }
        assert!(measurement("999999999999999999 h").is_some());
        let a=field_evidence("a","author".into(),Some("Q: 1 m"),"Q");
        let b=field_evidence("b","author".into(),Some("Q: 1 g"),"Q");
        assert_eq!(compare_measurements(&a,&b).unwrap().status,"incompatible_dimensions");
    }

    #[test]
    fn calendar_ranges_strict_and_inclusive(){
        for valid in ["0001-01-01","2000-02-29","2024-02-29","9999-12-31"]{assert!(calendar_day(valid).is_some());}
        for invalid in ["0000-01-01","1900-02-29","2026-02-29","2026-04-31","2026-13-01","2026-01-00","2026-1-01","01/02/2026","2026-01-01T00:00:00Z","２０２６-01-01"]{assert!(calendar_day(invalid).is_none(),"{invalid}");}
        assert!(date_range("2026-01-02/2026-01-01").is_none());
        assert!(date_range("2026-01-01/2026-01-02/2026-01-03").is_none());
        let a=date_range("2026-01-01/2026-01-10").unwrap();
        assert_eq!(compare_ranges(a,date_range("2026-01-10").unwrap()).status,"temporal_overlap");
        assert_eq!(compare_ranges(a,date_range("2026-01-11").unwrap()).status,"temporal_disjoint");
        assert_eq!(compare_ranges(a,date_range("2026-01-01/2026-01-10").unwrap()).status,"temporal_agreement");
        assert_eq!(compare_ranges(date_range("2026-01-01").unwrap(),date_range("2026-01-01/2026-01-01").unwrap()).status,"temporal_agreement");
    }

    #[test]
    fn symmetric_uncertainty_exact_intervals(){
        fn review(a:&str,b:&str)->UncertaintyComparison{
            let before=field_evidence("a","author".into(),Some(&format!("Q: {a}")),"Q");
            let after=field_evidence("b","author".into(),Some(&format!("Q: {b}")),"Q");
            compare_uncertainty(&before,&after).unwrap()
        }
        let equal=review("1 ± 0.1 kg","1000 g +/- 100 g");
        assert_eq!(equal.status,"uncertainty_equal");
        assert_eq!((equal.before_low.as_str(),equal.before_high.as_str()),("900","1100"));
        assert_eq!(review("10 ± 2 m","13 ± 1 m").status,"uncertainty_overlap");
        assert_eq!(review("10 ± 2 m","14 ± 1 m").status,"uncertainty_disjoint");
        assert_eq!(review("10 ± 2 m","10 ± 2 s").status,"uncertainty_incompatible");
        assert_eq!(review("-1 ± 0.5","-1 ± 0.5").before_low,"-1.5");
        assert_eq!(review("1 ± 0 m","1 ± 0 m").status,"uncertainty_equal");
        for value in ["1 ± -2 m","1 m ± 2","1 m ± 2 g","1 ± 2 ± 3","1 ± 5 %","1 ± NaN","1 ± 2 m/s","1 m","1 ±","± 1"]{
            assert!(uncertain_measurement(value).is_none(),"{value}");
        }
    }
}
