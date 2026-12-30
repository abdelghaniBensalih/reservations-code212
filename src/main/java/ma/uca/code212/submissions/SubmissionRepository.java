package ma.uca.code212.submissions;

import java.util.Optional;

public interface SubmissionRepository {
    Submission create(String project, String revision, String commitSha);

    Optional<Submission> find(String project, String revision);

    Submission recordBuildResult(String project, String revision, String commitSha,
                                 int buildNumber, boolean passed, String imageDigest);
}
