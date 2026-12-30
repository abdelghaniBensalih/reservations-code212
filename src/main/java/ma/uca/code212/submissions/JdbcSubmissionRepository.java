package ma.uca.code212.submissions;

import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.Objects;
import java.util.Optional;
import javax.sql.DataSource;

public final class JdbcSubmissionRepository implements SubmissionRepository {
    private final DataSource dataSource;

    public JdbcSubmissionRepository(DataSource dataSource) {
        this.dataSource = Objects.requireNonNull(dataSource, "La source de données est obligatoire");
    }

    @Override
    public Submission create(String project, String revision, String commitSha) {
        var submission = new Submission(project, revision, commitSha,
            SubmissionStatus.VERIFYING, null, null);
        String sql = """
            INSERT INTO submissions (project, revision, commit_sha, status)
            VALUES (?, ?, ?, ?)
            """;
        try (Connection connection = dataSource.getConnection();
             PreparedStatement statement = connection.prepareStatement(sql)) {
            statement.setString(1, submission.project());
            statement.setString(2, submission.revision());
            statement.setString(3, submission.commitSha());
            statement.setString(4, submission.status().name());
            statement.executeUpdate();
            return submission;
        } catch (SQLException exception) {
            throw new SubmissionPersistenceException("Impossible de créer la soumission", exception);
        }
    }

    @Override
    public Optional<Submission> find(String project, String revision) {
        String sql = """
            SELECT project, revision, commit_sha, status, build_number, image_digest
            FROM submissions
            WHERE project = ? AND revision = ?
            """;
        try (Connection connection = dataSource.getConnection();
             PreparedStatement statement = connection.prepareStatement(sql)) {
            statement.setString(1, project);
            statement.setString(2, revision);
            try (ResultSet result = statement.executeQuery()) {
                return result.next() ? Optional.of(readSubmission(result)) : Optional.empty();
            }
        } catch (SQLException exception) {
            throw new SubmissionPersistenceException("Impossible de lire la soumission", exception);
        }
    }

    @Override
    public Submission recordBuildResult(String project, String revision, String commitSha,
                                        int buildNumber, boolean passed, String imageDigest) {
        Submission requested = new Submission(project, revision, commitSha,
            passed ? SubmissionStatus.VERIFIED : SubmissionStatus.TO_FIX,
            buildNumber, imageDigest);

        try (Connection connection = dataSource.getConnection()) {
            connection.setAutoCommit(false);
            try {
                Submission current = findForUpdate(connection, project, revision);
                if (current == null) {
                    throw new IllegalArgumentException("La soumission n'existe pas");
                }
                if (!current.commitSha().equals(requested.commitSha())) {
                    throw new IllegalArgumentException("Le résultat du build concerne un autre SHA");
                }
                if (current.status() != SubmissionStatus.VERIFYING
                    && current.status() != SubmissionStatus.TO_FIX
                    && current.status() != SubmissionStatus.VERIFIED) {
                    throw new IllegalStateException("Le résultat de build ne peut plus modifier cette soumission");
                }
                if (current.buildNumber() != null && buildNumber < current.buildNumber()) {
                    throw new IllegalStateException("Un résultat de build plus ancien ne peut pas remplacer le courant");
                }
                if (current.buildNumber() != null && buildNumber == current.buildNumber()) {
                    if (current.status() == requested.status()
                        && Objects.equals(current.imageDigest(), requested.imageDigest())) {
                        connection.commit();
                        return current;
                    }
                    throw new IllegalStateException("Ce numéro de build possède déjà un résultat différent");
                }

                String sql = """
                    UPDATE submissions
                    SET status = ?, build_number = ?, image_digest = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE project = ? AND revision = ?
                    """;
                try (PreparedStatement statement = connection.prepareStatement(sql)) {
                    statement.setString(1, requested.status().name());
                    statement.setInt(2, requested.buildNumber());
                    statement.setString(3, requested.imageDigest());
                    statement.setString(4, requested.project());
                    statement.setString(5, requested.revision());
                    if (statement.executeUpdate() != 1) {
                        throw new SQLException("La soumission a disparu pendant l'enregistrement du résultat");
                    }
                }
                connection.commit();
                return requested;
            } catch (SQLException | RuntimeException exception) {
                try {
                    connection.rollback();
                } catch (SQLException rollbackException) {
                    exception.addSuppressed(rollbackException);
                }
                if (exception instanceof SQLException sqlException) {
                    throw new SubmissionPersistenceException(
                        "Impossible d'enregistrer le résultat du build", sqlException);
                }
                throw (RuntimeException) exception;
            }
        } catch (SQLException exception) {
            throw new SubmissionPersistenceException(
                "Impossible d'ouvrir une transaction pour le résultat du build", exception);
        }
    }

    private Submission findForUpdate(Connection connection, String project, String revision)
        throws SQLException {
        String sql = """
            SELECT project, revision, commit_sha, status, build_number, image_digest
            FROM submissions
            WHERE project = ? AND revision = ?
            FOR UPDATE
            """;
        try (PreparedStatement statement = connection.prepareStatement(sql)) {
            statement.setString(1, project);
            statement.setString(2, revision);
            try (ResultSet result = statement.executeQuery()) {
                return result.next() ? readSubmission(result) : null;
            }
        }
    }

    private Submission readSubmission(ResultSet result) throws SQLException {
        int buildNumber = result.getInt("build_number");
        Integer nullableBuildNumber = result.wasNull() ? null : buildNumber;
        return new Submission(
            result.getString("project"),
            result.getString("revision"),
            result.getString("commit_sha"),
            SubmissionStatus.valueOf(result.getString("status")),
            nullableBuildNumber,
            result.getString("image_digest")
        );
    }
}