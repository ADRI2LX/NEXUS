package org.nexus.local;
import java.nio.charset.StandardCharsets;
final class NativeCompute {
    private static final boolean LOADED;
    static {
        boolean ok;
        try { System.loadLibrary("nexus_mobile_core"); ok=true; }
        catch(UnsatisfiedLinkError e){ok=false;}
        LOADED=ok;
    }
    private static native long[] evaluateNative(byte[] expression);
    private static native byte[] discoverNative(byte[] target);
    static org.json.JSONArray discover(String target) throws org.json.JSONException {
        if(!LOADED)throw new IllegalStateException("Rust kernel unavailable");
        byte[] bytes=target.getBytes(StandardCharsets.UTF_8);
        if(bytes.length==0||bytes.length>64)throw new IllegalArgumentException("Invalid target");
        byte[] result=discoverNative(bytes);
        if(result==null||result.length>32768)throw new IllegalStateException("Discovery rejected");
        return new org.json.JSONArray(new String(result,StandardCharsets.UTF_8));
    }
    static long evaluate(String expression){
        if(!LOADED)throw new IllegalStateException("Rust kernel unavailable");
        byte[] bytes=expression.getBytes(StandardCharsets.UTF_8);
        if(bytes.length==0||bytes.length>16384)throw new IllegalArgumentException("Expression size");
        long[] result=evaluateNative(bytes);
        if(result==null||result.length!=2||result[0]==2)throw new IllegalStateException("Rust bridge error");
        if(result[0]!=0)throw new IllegalArgumentException("Invalid expression");
        return result[1];
    }
    private NativeCompute(){}
}
