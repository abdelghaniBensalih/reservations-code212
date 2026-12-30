package ma.uca.code212.submissions;

import java.util.Locale;
import java.util.Objects;
import java.util.regex.Pattern;

public record Submission(String project, String revision, String commitSha,
                         SubmissionStatus status, Integer buildNumber, String imageDigest) {
    private static final Pattern COMMIT_SHA = Pattern.compile("(?i)([0-9a-f]{40}|[0-9a-f]{64})");
    private static final Pattern IMAGE_DIGEST = Pattern.compile("sha256:[0-9a-f]{64}");

    public Submission {
        project = requireText(project, "Le projet est obligatoire");
        revision = requireText(revision, "La révision est obligatoire");
        commitSha = requireText(commitSha, "Le SHA du commit est obligatoire")
            .toLowerCase(Locale.ROOT);
        if (!COMMIT_SHA.matcher(commitSha).matches()) {
            throw new IllegalArgumentException("Le SHA doit contenir 40 ou 64 caractères hexadécimaux");
        }
        Objects.requireNonNull(status, "Le statut est obligatoire");
        if (buildNumber != null && buildNumber < 1) {
            throw new IllegalArgumentException("Le numéro de build doit être positif");
        }
        if (imageDigest != null && !IMAGE_DIGEST.matcher(imageDigest).matches()) {
            throw new IllegalArgumentException("Le digest doit être au format sha256:<64 caractères hexadécimaux>");
        }
    }

    private static String requireText(String value, String message) {
        if (value == null || value.isBlank()) {
            throw new IllegalArgumentException(message);
        }
        return value;
    }
}