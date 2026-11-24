from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('index_versions',
    sa.Column('collection_name', sa.String(length=128), nullable=False),
    sa.Column('logical_name', sa.String(length=64), nullable=False),
    sa.Column('schema_version', sa.Integer(), nullable=False),
    sa.Column('encoders', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('hnsw', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('point_count', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('activated_at', sa.DateTime(timezone=True), nullable=True),
    sa.PrimaryKeyConstraint('collection_name')
    )
    op.alter_column('image_embedding_cache', 'vector',
               existing_type=postgresql.ARRAY(sa.REAL()),
               type_=postgresql.ARRAY(sa.Float(precision=24)),
               existing_nullable=False)


def downgrade() -> None:
    op.alter_column('image_embedding_cache', 'vector',
               existing_type=postgresql.ARRAY(sa.Float(precision=24)),
               type_=postgresql.ARRAY(sa.REAL()),
               existing_nullable=False)
    op.drop_table('index_versions')
