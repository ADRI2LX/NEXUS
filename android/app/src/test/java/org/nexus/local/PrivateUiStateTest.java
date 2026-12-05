package org.nexus.local;
import android.os.Bundle;
import java.security.GeneralSecurityException;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;
import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=34)
public class PrivateUiStateTest {
    private SecretKey key()throws Exception{
        KeyGenerator g=KeyGenerator.getInstance("AES");g.init(256);return g.generateKey();
    }
    @Test public void editorStateRoundTrip()throws Exception{
        Bundle state=new Bundle();state.putString("body","Private text Éducation 水");
        state.putLong("editorId",42);state.putBoolean("editing",true);
        SecretKey key=key();byte[] encrypted=PrivateUiState.seal(state,key);
        Bundle result=PrivateUiState.open(encrypted,key);
        assertEquals("Private text Éducation 水",result.getString("body"));
        assertEquals(42,result.getLong("editorId"));assertTrue(result.getBoolean("editing"));
    }
    @Test public void wrongKeyAndTamperingRejected()throws Exception{
        Bundle state=new Bundle();state.putString("body","Private");
        SecretKey key=key();byte[] encrypted=PrivateUiState.seal(state,key);
        try{PrivateUiState.open(encrypted,key());fail("Wrong key accepted");}catch(GeneralSecurityException expected){}
        encrypted[encrypted.length-1]^=1;
        try{PrivateUiState.open(encrypted,key);fail("Tampering accepted");}catch(GeneralSecurityException expected){}
    }
    @Test public void oversizeRejected()throws Exception{
        Bundle state=new Bundle();state.putString("body","x".repeat(400000));
        try{PrivateUiState.seal(state,key());fail("Oversized state accepted");}catch(java.io.IOException expected){}
    }
}
