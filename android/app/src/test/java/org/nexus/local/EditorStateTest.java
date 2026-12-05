package org.nexus.local;
import android.os.Bundle;
import android.widget.EditText;
import android.view.WindowManager;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.SQLiteMode;
import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=34)
@SQLiteMode(SQLiteMode.Mode.NATIVE)
public class EditorStateTest {
    private SecretKey key()throws Exception{
        KeyGenerator g=KeyGenerator.getInstance("AES");g.init(256);return g.generateKey();
    }
    private ActivityController<OfflineActivity> launch(Bundle state,SecretKey key){
        ActivityController<OfflineActivity> ctl=Robolectric.buildActivity(OfflineActivity.class);
        ctl.get().uiStateCodec=new PrivateUiState.Codec(){
            public byte[] seal(Bundle input)throws java.io.IOException,java.security.GeneralSecurityException{return PrivateUiState.seal(input,key);}
            public Bundle open(byte[] input)throws java.io.IOException,java.security.GeneralSecurityException{return PrivateUiState.open(input,key);}
        };
        return ctl.create(state).start().resume();
    }
    private Bundle initial(){
        Bundle state=new Bundle();state.putBoolean("editing",true);
        state.putString("title","Research notes");state.putString("body","Unsaved discovery");
        return state;
    }
    @Test public void restoresUnsavedEditorAfterRecreation()throws Exception{
        SecretKey key=key();
        Bundle outer=new Bundle();outer.putByteArray(PrivateUiState.SEALED,PrivateUiState.seal(initial(),key));
        ActivityController<OfflineActivity> ctl=launch(outer,key);
        OfflineActivity activity=ctl.get();
        assertEquals("Research notes",((EditText)activity.findViewById(0x100001)).getText().toString());
        assertTrue((activity.getWindow().getAttributes().flags&WindowManager.LayoutParams.FLAG_SECURE)!=0);
        ((EditText)activity.findViewById(0x100002)).setText("Revised unsaved text");
        Bundle saved=new Bundle();
        ctl.pause().saveInstanceState(saved).stop().destroy();
        assertFalse(saved.containsKey("body"));assertFalse(saved.containsKey("title"));
        assertFalse(saved.containsKey("android:viewHierarchyState"));
        assertNotNull(saved.getByteArray(PrivateUiState.SEALED));
        assertEquals("Revised unsaved text",PrivateUiState.open(saved.getByteArray(PrivateUiState.SEALED),key).getString("body"));
        ActivityController<OfflineActivity> recreated=launch(saved,key);
        assertEquals("Revised unsaved text",((EditText)recreated.get().findViewById(0x100002)).getText().toString());
        recreated.pause().stop().destroy();
    }
    @Test public void rejectsLegacyPlaintextAndWrongKey()throws Exception{
        SecretKey key=key();
        ActivityController<OfflineActivity> legacy=launch(initial(),key);
        assertNull(legacy.get().findViewById(0x100002));
        legacy.pause().stop().destroy();
        Bundle outer=new Bundle();outer.putByteArray(PrivateUiState.SEALED,PrivateUiState.seal(initial(),key));
        ActivityController<OfflineActivity> wrong=launch(outer,key());
        assertNull(wrong.get().findViewById(0x100002));
        wrong.pause().stop().destroy();
    }
}
