//! Deterministic bounded integer arithmetic verifier. No native code execution.
use serde::Serialize;
use std::io;
use crate::invalid;
#[derive(Debug,Serialize)]
pub struct ArithmeticReport{pub actual:i64,pub expected:i64,pub matches:bool}
pub fn evaluate(expression:&str)->io::Result<i64>{
    if expression.len()>16384{return Err(invalid("expression too long"));}
    let mut stack:Vec<i64>=Vec::new();
    for (i,token) in expression.split_whitespace().enumerate(){
        if i>=1024{return Err(invalid("too many tokens"));}
        match token{
            "+"|"-"|"*"|"/"|"%"=>{
                let b=stack.pop().ok_or_else(||invalid("missing operand"))?;
                let a=stack.pop().ok_or_else(||invalid("missing operand"))?;
                let v=match token{"+"=>a.checked_add(b),"-"=>a.checked_sub(b),"*"=>a.checked_mul(b),"/"=>a.checked_div(b),_=>a.checked_rem(b)}.ok_or_else(||invalid("overflow or zero divisor"))?;
                stack.push(v);
            },
            _=>stack.push(token.parse().map_err(|_|invalid("unknown token"))?),
        }
    }
    if stack.len()!=1{return Err(invalid("expected one result"));}
    Ok(stack[0])
}
pub fn check(expression:&str,expected:i64)->io::Result<ArithmeticReport>{
    let actual=evaluate(expression)?;
    Ok(ArithmeticReport{actual,expected,matches:actual==expected})
}
#[cfg(test)]
mod tests{
    use super::*;
    #[test]
    fn validates_and_rejects(){
        assert!(check("2 3 + 4 *",20).unwrap().matches);
        assert!(!check("2 3 +",6).unwrap().matches);
        assert!(evaluate("1 0 /").is_err());
        assert!(evaluate("9223372036854775807 1 +").is_err());
        assert!(evaluate("1 2").is_err());
    }
}
