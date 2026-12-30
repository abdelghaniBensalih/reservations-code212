package ma.uca.code212.submissions;

import javax.sql.DataSource;
import org.flywaydb.core.Flyway;
import org.postgresql.ds.PGSimpleDataSource;

public final class SubmissionDatabase {
    private final PGSimpleDataSource dataSource;

    public SubmissionDatabase(String jdbcUrl, String username, String password) {
        dataSource = new PGSimpleDataSource();
        dataSource.setURL(jdbcUrl);
        dataSource.setUser(username);
        dataSource.setPassword(password);
    }

    public DataSource dataSource() {
        return dataSource;
    }

    public void migrate() {
        Flyway.configure()
            .dataSource(dataSource)
            .locations("classpath:db/migration")
            .load()
            .migrate();
    }
}