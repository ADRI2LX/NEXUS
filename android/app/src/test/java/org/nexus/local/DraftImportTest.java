package org.nexus.local;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import org.junit.Test;
import static org.junit.Assert.*;
public class DraftImportTest {
    @Test public void readsUtf8()throws Exception{
        assertEquals("Éducation",DraftImport.read(new ByteArrayInputStream("Éducation".getBytes(StandardCharsets.UTF_8))));
        assertEquals("Maji",DraftImport.read(new ByteArrayInputStream("\uFEFFMaji".getBytes(StandardCharsets.UTF_8))));
    }
    @Test public void rejectsMalformedAndOversized(){
        for(byte[] data:new byte[][]{new byte[]{(byte)0xff},new byte[DraftImport.MAX_BYTES+1]," ".getBytes(StandardCharsets.UTF_8),"x".repeat(DraftRules.MAX_TEXT+1).getBytes(StandardCharsets.UTF_8),new byte[]{65,0,66}}){
            assertThrows(IOException.class,()->DraftImport.read(new ByteArrayInputStream(data)));
        }
    }
}
