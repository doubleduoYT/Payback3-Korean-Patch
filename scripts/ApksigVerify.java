import com.android.apksig.ApkVerifier;
import java.io.File;

/** Verifies an APK with Google's apksig library (v1 checked via minSdk 18). */
public class ApksigVerify {
  public static void main(String[] a) throws Exception {
    ApkVerifier.Result r = new ApkVerifier.Builder(new File(a[0]))
        .setMinCheckedPlatformVersion(a.length > 1 ? Integer.parseInt(a[1]) : 28).build().verify();
    System.out.println("verified=" + r.isVerified() + " v1=" + r.isVerifiedUsingV1Scheme()
        + " v2=" + r.isVerifiedUsingV2Scheme());
    for (Object e : r.getErrors()) System.out.println("ERROR " + e);
    System.exit(r.isVerified() ? 0 : 1);
  }
}
