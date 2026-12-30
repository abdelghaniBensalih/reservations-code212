package ma.uca.code212.buildresult;

public record BuildResult(String commit, int buildNumber, boolean passed) {
    public BuildResult {
        if (commit == null || commit.isBlank()) {
            throw new IllegalArgumentException("Le commit est obligatoire");
        }
        if (buildNumber < 1) {
            throw new IllegalArgumentException("Le numéro de build doit être positif");
        }
    }
}