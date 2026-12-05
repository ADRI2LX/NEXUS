//! Deterministic exact arithmetic. Inputs are bounded signed 64-bit integers;
//! intermediate products use checked i128 and never silently round.
use std::io;
fn invalid()->io::Error{io::Error::new(io::ErrorKind::InvalidData,"invalid scientific expression, zero divisor or overflow")}
fn gcd(mut a:u128,mut b:u128)->u128{while b!=0{let r=a%b;a=b;b=r;}a}
fn ratio(mut n:i128,mut d:i128)->io::Result<String>{
    if d==0{return Err(invalid());}
    let g=gcd(n.unsigned_abs(),d.unsigned_abs());
    let g=i128::try_from(g).map_err(|_|invalid())?;
    n/=g;d/=g;
    if d<0{n=n.checked_neg().ok_or_else(invalid)?;d=d.checked_neg().ok_or_else(invalid)?;}
    Ok(if d==1{n.to_string()}else{format!("{n}/{d}")})
}
fn integers(values:&[&str])->io::Result<Vec<i128>>{
    values.iter().map(|s|s.parse::<i64>().map(i128::from).map_err(|_|invalid())).collect()
}
pub fn evaluate(input:&str)->io::Result<String>{
    if input.len()>crate::MAX_EXPRESSION_BYTES{return Err(invalid());}
    let args:Vec<_>=input.split_whitespace().take(1025).collect();
    if args.len()<2||args.len()>1024{return Err(invalid());}
    match args[0]{
        "fraction" if args.len()==6=>{
            let v=integers(&args[1..5])?;let(a,b,c,d)=(v[0],v[1],v[2],v[3]);
            if b==0||d==0{return Err(invalid());}
            let ad=a.checked_mul(d).ok_or_else(invalid)?;let bc=b.checked_mul(c).ok_or_else(invalid)?;
            let (n,den)=match args[5]{
                "+"=>(ad.checked_add(bc),b.checked_mul(d)),
                "-"=>(ad.checked_sub(bc),b.checked_mul(d)),
                "*"=>(a.checked_mul(c),b.checked_mul(d)),
                "/"=>(a.checked_mul(d),b.checked_mul(c)),
                _=>return Err(invalid())
            };
            ratio(n.ok_or_else(invalid)?,den.ok_or_else(invalid)?)
        },
        "linear" if args.len()==3=>{
            let v=integers(&args[1..])?;
            if v[0]==0{return Ok(if v[1]==0{"infinitely many solutions"}else{"no solution"}.into());}
            ratio(-v[1],v[0])
        },
        "gcd"|"lcm" if args.len()==3=>{
            let v=integers(&args[1..])?;let(a,b)=(v[0].unsigned_abs(),v[1].unsigned_abs());let g=gcd(a,b);
            let result=if args[0]=="gcd"{g}else if g==0{0}else{(a/g).checked_mul(b).ok_or_else(invalid)?};
            Ok(result.to_string())
        },
        "mean"|"stats"=>{
            let mut v=integers(&args[1..])?;let sum=v.iter().try_fold(0i128,|a,b|a.checked_add(*b)).ok_or_else(invalid)?;
            let mean=ratio(sum,v.len() as i128)?;
            if args[0]=="mean"{return Ok(mean);}
            v.sort_unstable();let mid=v.len()/2;
            let median=if v.len()%2==0{ratio(v[mid-1]+v[mid],2)?}else{v[mid].to_string()};
            Ok(format!("n={}\nmin={}\nmax={}\nmean={}\nmedian={}",v.len(),v[0],v[v.len()-1],mean,median))
        },
        "poly" if args.len()>=3=>{
            let v=integers(&args[1..])?;let x=v[0];
            let result=v[1..].iter().try_fold(0i128,|a,b|a.checked_mul(x)?.checked_add(*b)).ok_or_else(invalid)?;
            Ok(result.to_string())
        },
        _=>Err(invalid())
    }
}
#[cfg(test)]
mod tests{
    use super::*;
    #[test]
    fn exact_and_bounded(){
        for (input,want) in [("fraction 1 3 1 6 +","1/2"),("fraction -1 -3 1 6 /","2"),("linear 3 2","-2/3"),("linear 0 0","infinitely many solutions"),("gcd -12 18","6"),("lcm 12 18","36"),("poly 2 3 4 5","25"),("mean 1 2 4","7/3"),("stats 1 4 2 3","n=4\nmin=1\nmax=4\nmean=5/2\nmedian=5/2")]{assert_eq!(evaluate(input).unwrap(),want);}
        for input in ["fraction 1 0 2 3 +","fraction 1 2 0 3 /","poly 9223372036854775807 9223372036854775807 9 9 9","mean","mean NaN","linear 1 2 3"]{assert!(evaluate(input).is_err());}
    }
}
