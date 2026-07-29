package demo.service;

public class AuditService {

    private final CryptoUtil cryptoUtil;

    public AuditService(CryptoUtil cryptoUtil) {
        this.cryptoUtil = cryptoUtil;
    }

    public void recordAccess(String action) {
        String signature = cryptoUtil.sign(action);
        System.out.println("audit: " + action + " sig=" + signature);
    }
}
