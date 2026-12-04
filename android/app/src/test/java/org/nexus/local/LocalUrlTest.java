package org.nexus.local;
import org.junit.Test;
import static org.junit.Assert.*;
public class LocalUrlTest {
    @Test public void onlyExactLoopbackOrigin(){
        assertTrue(LocalUrl.allowed("http://127.0.0.1:8080/library?q=water"));
        for(String url:new String[]{"http://127.0.0.1:8081/","http://127.0.0.1.evil.test:8080/","https://127.0.0.1:8080/","file:///tmp/key","http://evil.test:8080/","http://user@127.0.0.1:8080/","javascript:alert(1)","http://localhost:8080/"}){
            assertFalse(url,LocalUrl.allowed(url));
        }
    }
}
