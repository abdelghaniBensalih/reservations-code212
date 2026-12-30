package ma.uca.code212.submissions;

import java.sql.SQLException;
import javax.sql.DataSource;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

@Testcontainers
class JdbcSubmissionRepositoryTest {
    private static final String SHA_V1 = "a".repeat(40);
    private static final String SHA_V2 = "b".repeat(40);
    private static final String IMAGE_DIGEST = "sha256:" + "c".repeat(64);

    @Container
    private static final PostgreSQLContainer<?> POSTGRES =
        new PostgreSQLContainer<>("postgres:16-alpine");

    private static DataSource dataSource;
    private static JdbcSubmissionRepository repository;

    @BeforeAll
    static void migrateDatabase() {
        var database = new SubmissionDatabase(
            POSTGRES.getJdbcUrl(), POSTGRES.getUsername(), POSTGRES.getPassword());
        database.migrate();
        dataSource = database.dataSource();
        repository = new JdbcSubmissionRepository(dataSource);
    }

    @BeforeEach
    void clearSubmissions() throws SQLException {
        try (var connection = dataSource.getConnection();
             var statement = connection.createStatement()) {
            statement.execute("TRUNCATE TABLE submissions");
        }
    }

    @Test
    void keepsDifferentRevisionsOfTheSameProject() {
        var version1 = repository.create("code212", "V1", SHA_V1);
        var version2 = repository.create("code212", "V2", SHA_V2);

        assertEquals("V1", repository.find("code212", "V1").orElseThrow().revision());
        assertEquals("V2", repository.find("code212", "V2").orElseThrow().revision());
        assertEquals(SHA_V1, version1.commitSha());
        assertEquals(SHA_V2, version2.commitSha());
    }

    @Test
    void databaseRejectsDuplicateProjectAndRevision() {
        repository.create("code212", "V1", SHA_V1);

        assertThrows(SubmissionPersistenceException.class,
            () -> repository.create("code212", "V1", SHA_V2));
    }

    @Test
    void rejectsBuildResultForAnotherCommit() {
        repository.create("code212", "V1", SHA_V1);

        assertThrows(IllegalArgumentException.class,
            () -> repository.recordBuildResult(
                "code212", "V1", SHA_V2, 12, true, IMAGE_DIGEST));

        assertEquals(SubmissionStatus.VERIFYING,
            repository.find("code212", "V1").orElseThrow().status());
    }

    @Test
    void persistsBuildStatusAndDigestAndAcceptsAnIdenticalRetry() {
        repository.create("code212", "V2", SHA_V2);

        var first = repository.recordBuildResult(
            "code212", "V2", SHA_V2, 13, true, IMAGE_DIGEST);
        var retry = repository.recordBuildResult(
            "code212", "V2", SHA_V2, 13, true, IMAGE_DIGEST);
        var stored = repository.find("code212", "V2").orElseThrow();

        assertEquals(first, retry);
        assertEquals(SubmissionStatus.VERIFIED, stored.status());
        assertEquals(13, stored.buildNumber());
        assertEquals(IMAGE_DIGEST, stored.imageDigest());
    }

    @Test
    void rejectsConflictingRetryForTheSameBuildNumber() {
        repository.create("code212", "V1", SHA_V1);
        repository.recordBuildResult("code212", "V1", SHA_V1, 7, false, null);

        assertThrows(IllegalStateException.class,
            () -> repository.recordBuildResult("code212", "V1", SHA_V1, 7, true, null));
        assertEquals(SubmissionStatus.TO_FIX,
            repository.find("code212", "V1").orElseThrow().status());
    }

    @Test
    void appliesTheFlywayMigrationBeforeRepositoryTests() throws SQLException {
        try (var connection = dataSource.getConnection();
             var statement = connection.createStatement();
             var result = statement.executeQuery(
                 "SELECT COUNT(*) FROM flyway_schema_history WHERE version = '1' AND success")) {
            assertTrue(result.next());
            assertEquals(1, result.getInt(1));
        }
    }
}