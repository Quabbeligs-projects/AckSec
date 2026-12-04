"""recovery_code table

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-04
"""
from alembic import op

revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE recovery_code (
            id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
            customer_id BIGINT UNSIGNED NOT NULL,
            code_hash VARCHAR(255) NOT NULL,
            used_at DATETIME NULL,
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,

            PRIMARY KEY (id),
            KEY ix_recovery_code_customer (customer_id),

            CONSTRAINT fk_recovery_code_customer FOREIGN KEY (customer_id)
                REFERENCES customer (id) ON DELETE RESTRICT ON UPDATE RESTRICT,

            CONSTRAINT ck_recovery_code_hash CHECK (code_hash LIKE '$argon2id$%')
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
    """)

    op.execute("GRANT SELECT, INSERT, DELETE ON recovery_code TO 'acksec_app'@'%'")
    op.execute("GRANT UPDATE (used_at) ON recovery_code TO 'acksec_app'@'%'")

def downgrade():
    op.execute("REVOKE UPDATE (used_at) ON recovery_code FROM 'acksec_app'@'%'")
    op.execute("REVOKE SELECT, INSERT, DELETE ON recovery_code FROM 'acksec_app'@'%'")
    op.execute("DROP TABLE recovery_code")
