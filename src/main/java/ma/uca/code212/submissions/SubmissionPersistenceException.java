package ma.uca.code212.submissions;

public final class SubmissionPersistenceException extends RuntimeException {
    private static final long serialVersionUID = 1L;

    public SubmissionPersistenceException(String message, Throwable cause) {
        super(message, cause);
    }
}