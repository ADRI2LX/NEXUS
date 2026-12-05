package org.nexus.local;

import java.io.File;
import java.util.LinkedHashMap;
import java.util.Map;

/** Metadata-only, read-only mobile security snapshot. No key access or decryption. */
final class MobileSecurityStatus {
    private MobileSecurityStatus(){}
    static String fileState(File file){
        try{
            java.nio.file.attribute.BasicFileAttributes a=java.nio.file.Files.readAttributes(
                file.toPath(),java.nio.file.attribute.BasicFileAttributes.class,java.nio.file.LinkOption.NOFOLLOW_LINKS);
            if(!a.isRegularFile())return "not_regular";
            return a.size()==0?"empty":"present_unverified";
        }catch(java.nio.file.NoSuchFileException e){return "missing";}
        catch(java.io.IOException|SecurityException e){return "unavailable";}
    }
    static Map<String,String> report(boolean selected,boolean localAuth,boolean deviceSecure,File encrypted,File legacy,File recovery){
        Map<String,String> result=new LinkedHashMap<>();
        result.put("schema","1");
        result.put("scope","local_configuration_and_file_metadata");
        result.put("active_mode",selected?"encrypted_selected":"standard");
        result.put("active_file",fileState(encrypted));
        result.put("legacy_file",fileState(legacy));
        result.put("recovery_file",fileState(recovery));
        result.put("interface_lock",localAuth?"enabled":"disabled");
        result.put("device_credential",deviceSecure?"configured":"not_configured_or_unavailable");
        result.put("key_validation","not_performed");
        result.put("signed_library_encryption","not_implemented");
        result.put("backup_verification","not_performed");
        result.put("production_certified","false");
        return result;
    }
}
