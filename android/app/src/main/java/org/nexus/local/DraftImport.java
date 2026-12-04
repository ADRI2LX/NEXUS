package org.nexus.local;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.ByteBuffer;
import java.nio.charset.CodingErrorAction;
import java.nio.charset.StandardCharsets;

final class DraftImport {
    static final int MAX_BYTES=128*1024;
    static String read(InputStream input)throws IOException{
        if(input==null)throw new IOException("No input");
        ByteArrayOutputStream bytes=new ByteArrayOutputStream();
        byte[] buffer=new byte[4096];
        int n;
        while((n=input.read(buffer))!=-1){
            if(n==0)throw new IOException("No progress");
            if(bytes.size()+n>MAX_BYTES)throw new IOException("Import exceeds limit");
            bytes.write(buffer,0,n);
        }
        String text=StandardCharsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT)
            .onUnmappableCharacter(CodingErrorAction.REPORT).decode(ByteBuffer.wrap(bytes.toByteArray())).toString();
        if(text.startsWith("\uFEFF"))text=text.substring(1);
        if(text.trim().isEmpty()||text.length()>DraftRules.MAX_TEXT||text.indexOf(0)>=0)
            throw new IOException("Invalid draft text");
        return text;
    }
    private DraftImport(){}
}
