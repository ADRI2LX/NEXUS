//! Shared bounded computation kernel, independent of storage, network and UI.
pub mod science;
use std::io;
pub const MAX_EXPRESSION_BYTES:usize=16384;
fn invalid(message:&str)->io::Error{io::Error::new(io::ErrorKind::InvalidData,message)}
pub fn evaluate(expression:&str)->io::Result<i64>{
    if expression.len()>MAX_EXPRESSION_BYTES{return Err(invalid("expression too long"));}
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

#[cfg(test)]
mod tests{
    use super::*;
    #[test]
    fn bounded_kernel(){
        assert_eq!(evaluate("2 3 + 4 *").unwrap(),20);
        assert_eq!(evaluate("-9 2 /").unwrap(),-4);
        for expr in ["","1 0 /","9223372036854775807 1 +","1 2","1 2 ^"]{assert!(evaluate(expr).is_err());}
        assert!(evaluate(&"1 ".repeat(1025)).is_err());
    }
}
