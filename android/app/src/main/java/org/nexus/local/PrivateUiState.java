package org.nexus.local;

import android.os.Bundle;
import android.os.Parcel;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import java.io.IOException;
import java.security.GeneralSecurityException;
import java.security.KeyStore;
import java.util.Arrays;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;

/** Authenticated activity-recreation state, separate key from active storage. */
final class PrivateUiState {
    static final String SEALED="nexus.private.ui.v1";
    static final String LOST="nexus.private.ui.unavailable";
    private static final String ALIAS="org.nexus.local.ui-state.v1";
    private static final int MAX=384*1024;
    private static synchronized SecretKey key(boolean create)throws GeneralSecurityException,IOException{
        KeyStore store=KeyStore.getInstance("AndroidKeyStore");store.load(null);
        if(store.containsAlias(ALIAS)){
            java.security.Key existing=store.getKey(ALIAS,null);
            if(existing instanceof SecretKey)return (SecretKey)existing;
            throw new GeneralSecurityException("Invalid state key");
        }
        if(!create)throw new GeneralSecurityException("State key unavailable");
        KeyGenerator generator=KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES,"AndroidKeyStore");
        generator.init(new KeyGenParameterSpec.Builder(ALIAS,KeyProperties.PURPOSE_ENCRYPT|KeyProperties.PURPOSE_DECRYPT)
            .setKeySize(256).setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).setRandomizedEncryptionRequired(true).build());
        return generator.generateKey();
    }
    static byte[] seal(Bundle state)throws GeneralSecurityException,IOException{return seal(state,key(true));}
    static Bundle open(byte[] data)throws GeneralSecurityException,IOException{return open(data,key(false));}
    static byte[] seal(Bundle state,SecretKey key)throws GeneralSecurityException,IOException{
        Parcel parcel=Parcel.obtain();
        byte[] bytes=null;
        try{
            parcel.writeBundle(state);
            if(parcel.dataSize()>MAX)throw new IOException("UI state exceeds limit");
            bytes=parcel.marshall();
            return DeviceDraftVault.seal(key,bytes);
        }finally{
            if(bytes!=null)Arrays.fill(bytes,(byte)0);
            parcel.recycle();
        }
    }
    static Bundle open(byte[] data,SecretKey key)throws GeneralSecurityException,IOException{
        if(data==null||data.length>MAX+36)throw new IOException("Invalid UI state");
        byte[] plain=DeviceDraftVault.open(key,data);
        Parcel parcel=Parcel.obtain();
        try{
            parcel.unmarshall(plain,0,plain.length);parcel.setDataPosition(0);
            Bundle state=parcel.readBundle(PrivateUiState.class.getClassLoader());
            if(state==null||parcel.dataAvail()!=0)throw new IOException("Invalid UI state");
            return state;
        }finally{Arrays.fill(plain,(byte)0);parcel.recycle();}
    }
    interface Codec {
        byte[] seal(Bundle state)throws GeneralSecurityException,IOException;
        Bundle open(byte[] data)throws GeneralSecurityException,IOException;
    }
    static final Codec DEVICE=new Codec(){
        public byte[] seal(Bundle state)throws GeneralSecurityException,IOException{return PrivateUiState.seal(state);}
        public Bundle open(byte[] data)throws GeneralSecurityException,IOException{return PrivateUiState.open(data);}
    };
    private PrivateUiState(){}
}
