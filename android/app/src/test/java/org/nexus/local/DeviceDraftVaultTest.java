package org.nexus.local;

import org.junit.Test;
import static org.junit.Assert.*;
import java.security.GeneralSecurityException;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;

public class DeviceDraftVaultTest {
    private SecretKey key()throws Exception{
        KeyGenerator g=KeyGenerator.getInstance("AES");g.init(256);return g.generateKey();
    }
    private void rejected(SecretKey key,byte[] data)throws Exception{
        try{DeviceDraftVault.open(key,data);fail("Damaged recovery copy accepted");}
        catch(GeneralSecurityException expected){}
    }
    @Test public void authenticatedRoundTripAndRandomNonce()throws Exception{
        SecretKey key=key();
        byte[] text="Private research Éducation".getBytes(StandardCharsets.UTF_8);
        byte[] first=DeviceDraftVault.seal(key,text),second=DeviceDraftVault.seal(key,text);
        assertArrayEquals(text,DeviceDraftVault.open(key,first));
        assertFalse(Arrays.equals(first,second));
        assertFalse(Arrays.equals(Arrays.copyOfRange(first,8,20),Arrays.copyOfRange(second,8,20)));
    }
    @Test public void rejectsWrongKeyTamperingAndTruncation()throws Exception{
        SecretKey key=key();
        byte[] original=DeviceDraftVault.seal(key,new byte[]{1,2,3});
        rejected(key(),original);
        for(int i:new int[]{0,8,original.length-1}){
            byte[] altered=original.clone();altered[i]^=1;rejected(key,altered);
        }
        rejected(key,Arrays.copyOf(original,original.length-1));
    }
    @Test public void rejectsInvalidSize()throws Exception{
        SecretKey key=key();
        for(int size:new int[]{0,DraftBackup.MAX_BYTES+1}){
            try{DeviceDraftVault.seal(key,new byte[size]);fail("Invalid input accepted");}
            catch(GeneralSecurityException expected){}
        }
    }
}
