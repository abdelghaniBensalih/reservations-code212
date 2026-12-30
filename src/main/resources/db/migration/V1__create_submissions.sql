CREATE TABLE submissions (
    project VARCHAR(200) NOT NULL,
    revision VARCHAR(100) NOT NULL,
    commit_sha VARCHAR(64) NOT NULL,
    status VARCHAR(20) NOT NULL,
    build_number INTEGER,
    image_digest VARCHAR(71),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT submissions_project_revision_unique UNIQUE (project, revision),
    CONSTRAINT submissions_commit_sha_format CHECK (commit_sha ~ '^[0-9a-f]{40}([0-9a-f]{24})?$'),
    CONSTRAINT submissions_status_valid CHECK (
        status IN ('VERIFYING', 'TO_FIX', 'VERIFIED', 'DEPLOYING', 'READY', 'DEPLOY_FAILED')
    ),
    CONSTRAINT submissions_build_number_positive CHECK (build_number IS NULL OR build_number > 0),
    CONSTRAINT submissions_image_digest_format CHECK (
        image_digest IS NULL OR image_digest ~ '^sha256:[0-9a-f]{64}$'
    )
);