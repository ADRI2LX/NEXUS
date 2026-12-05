package org.nexus.local;

import android.content.Context;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.AtomicFile;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.KeyStore;
import java.util.Arrays;
import java.util.List;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/** Device-local recovery copy, not an encrypted active database or portable backup. */
final class DeviceDraftVault {
    private static final String ALIAS="org.nexus.local.draft-recovery.v1";
    private static final byte[] MAGIC="NXDRFT01".getBytes(StandardCharsets.US_ASCII);
    private static final int IV=12,TAG=16,HEADER=8+IV,MAX=DraftBackup.MAX_BYTES+HEADER+TAG;
    private final AtomicFile file;
    DeviceDraftVault(Context context){
        file=new AtomicFile(new File(context.getNoBackupFilesDir(),"draft-recovery.nxd"));
    }
    private SecretKey key(boolean create)throws GeneralSecurityException,IOException{
        KeyStore keys=KeyStore.getInstance("AndroidKeyStore");
        keys.load(null);
        if(keys.containsAlias(ALIAS)){
            java.security.Key key=keys.getKey(ALIAS,null);
            if(!(key instanceof SecretKey))throw new GeneralSecurityException("Invalid recovery key");
            return (SecretKey)key;
        }
        if(!create||file.getBaseFile().exists()||new File(file.getBaseFile().getPath()+".bak").exists()
                ||new File(file.getBaseFile().getPath()+".new").exists())
            throw new GeneralSecurityException("Recovery key unavailable");
        KeyGenerator generator=KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES,"AndroidKeyStore");
        generator.init(new KeyGenParameterSpec.Builder(ALIAS,KeyProperties.PURPOSE_ENCRYPT|KeyProperties.PURPOSE_DECRYPT)
            .setKeySize(256).setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setRandomizedEncryptionRequired(true).build());
        return generator.generateKey();
    }
    static byte[] seal(SecretKey key,byte[] plain)throws GeneralSecurityException{
        if(plain.length==0||plain.length>DraftBackup.MAX_BYTES)throw new GeneralSecurityException("Draft size");
        Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.ENCRYPT_MODE,key);
        byte[] nonce=cipher.getIV();
        if(nonce.length!=IV)throw new GeneralSecurityException("Invalid nonce");
        cipher.updateAAD(MAGIC);
        byte[] ciphertext=cipher.doFinal(plain);
        byte[] envelope=new byte[HEADER+ciphertext.length];
        System.arraycopy(MAGIC,0,envelope,0,MAGIC.length);
        System.arraycopy(nonce,0,envelope,MAGIC.length,IV);
        System.arraycopy(ciphertext,0,envelope,HEADER,ciphertext.length);
        return envelope;
    }
    static byte[] open(SecretKey key,byte[] envelope)throws GeneralSecurityException{
        if(envelope.length<=HEADER+TAG||envelope.length>MAX||
                !Arrays.equals(MAGIC,Arrays.copyOf(envelope,MAGIC.length)))
            throw new GeneralSecurityException("Invalid recovery envelope");
        Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.DECRYPT_MODE,key,new GCMParameterSpec(128,envelope,MAGIC.length,IV));
        cipher.updateAAD(MAGIC);
        return cipher.doFinal(envelope,HEADER,envelope.length-HEADER);
    }
    private byte[] read()throws IOException{
        try(InputStream in=file.openRead();ByteArrayOutputStream bytes=new ByteArrayOutputStream()){
            byte[] buffer=new byte[8192];int n;
            while((n=in.read(buffer))!=-1){
                if(n==0||bytes.size()+n>MAX)throw new IOException("Recovery copy exceeds limit");
                bytes.write(buffer,0,n);
            }
            return bytes.toByteArray();
        }
    }
    // Serialize operations across activity recreation in the same process.
    int save(List<DraftBackup.Entry> entries)throws GeneralSecurityException,IOException{
        synchronized(DeviceDraftVault.class){
            SecretKey secret=key(true);
            byte[] plain=DraftBackup.encode(entries);
            try{
                byte[] envelope=seal(secret,plain);
                // Verify the new envelope before touching the old copy.
                byte[] checked=open(secret,envelope);
                try{if(!Arrays.equals(plain,checked))throw new GeneralSecurityException("Recovery verification failed");}
                finally{Arrays.fill(checked,(byte)0);}
                FileOutputStream out=file.startWrite();
                try{
                    out.write(envelope);
                    out.getFD().sync();
                    file.finishWrite(out);
                }catch(IOException|RuntimeException e){file.failWrite(out);throw e;}
                if(!Arrays.equals(envelope,read()))throw new IOException("Recovery publication failed");
                return entries.size();
            }finally{Arrays.fill(plain,(byte)0);}
        }
    }
    List<DraftBackup.Entry> restore()throws GeneralSecurityException,IOException{
        synchronized(DeviceDraftVault.class){
            byte[] plain=open(key(false),read());
            try{return DraftBackup.decode(new ByteArrayInputStream(plain));}
            finally{Arrays.fill(plain,(byte)0);}
        }
    }
}
