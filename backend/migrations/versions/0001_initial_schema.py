from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('evaluation_runs',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('run_id', sa.String(length=128), nullable=False),
    sa.Column('run_type', sa.String(length=32), nullable=False),
    sa.Column('config_hash', sa.String(length=64), nullable=False),
    sa.Column('dataset_hash', sa.String(length=64), nullable=False),
    sa.Column('index_version', sa.String(length=64), nullable=False),
    sa.Column('artifact_ref', sa.Text(), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('run_id')
    )
    op.create_table('image_embedding_cache',
    sa.Column('sha256', sa.String(length=64), nullable=False),
    sa.Column('model_revision', sa.String(length=64), nullable=False),
    sa.Column('preprocessing_version', sa.String(length=32), nullable=False),
    sa.Column('vector', postgresql.ARRAY(sa.Float(precision=24)), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('sha256', 'model_revision', 'preprocessing_version')
    )
    op.create_table('ingestion_runs',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('source', sa.String(length=32), nullable=False),
    sa.Column('mode', sa.String(length=32), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('status', sa.String(length=32), nullable=False),
    sa.Column('snapshot_hash', sa.String(length=64), nullable=True),
    sa.Column('manifest_ref', sa.Text(), nullable=True),
    sa.Column('counts_json', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('error_summary', sa.Text(), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('jobs',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('job_type', sa.String(length=48), nullable=False),
    sa.Column('entity_id', sa.UUID(), nullable=True),
    sa.Column('revision', sa.Integer(), nullable=True),
    sa.Column('dedupe_key', sa.String(length=200), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('attempts', sa.Integer(), nullable=False),
    sa.Column('available_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('lease_until', sa.DateTime(timezone=True), nullable=True),
    sa.Column('worker_id', sa.String(length=64), nullable=True),
    sa.Column('payload_json', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('error_code', sa.String(length=64), nullable=True),
    sa.Column('error_message', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('dedupe_key')
    )
    op.create_index('ix_jobs_claimable', 'jobs', ['status', 'available_at'], unique=False, postgresql_where=sa.text("status IN ('pending', 'running')"))
    op.create_table('recalls',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('source', sa.String(length=32), nullable=False),
    sa.Column('source_id', sa.String(length=64), nullable=False),
    sa.Column('recall_number', sa.String(length=64), nullable=True),
    sa.Column('title', sa.Text(), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('source_url', sa.Text(), nullable=True),
    sa.Column('recall_date', sa.Date(), nullable=True),
    sa.Column('last_publish_date', sa.Date(), nullable=True),
    sa.Column('hazard_summary', sa.Text(), nullable=False),
    sa.Column('remedy_summary', sa.Text(), nullable=False),
    sa.Column('details', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('source_hash', sa.String(length=64), nullable=False),
    sa.Column('revision', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=32), nullable=False),
    sa.Column('raw_ref', sa.Text(), nullable=False),
    sa.Column('indexed_revision', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('source', 'source_id', name='uq_recalls_source_source_id')
    )
    op.create_index('ix_recalls_last_publish_date', 'recalls', ['last_publish_date'], unique=False)
    op.create_index('ix_recalls_recall_date', 'recalls', ['recall_date'], unique=False)
    op.create_table('users',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('email', sa.String(length=320), nullable=False),
    sa.Column('password_hash', sa.Text(), nullable=False),
    sa.Column('is_demo', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('email')
    )
    op.create_table('ingestion_quarantine',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('run_id', sa.UUID(), nullable=False),
    sa.Column('source_id', sa.String(length=64), nullable=True),
    sa.Column('reason', sa.Text(), nullable=False),
    sa.Column('record_index', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['run_id'], ['ingestion_runs.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('inventory_items',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('description', sa.String(length=500), nullable=False),
    sa.Column('brand', sa.String(length=120), nullable=True),
    sa.Column('brand_norm', sa.String(length=128), nullable=True),
    sa.Column('model', sa.String(length=120), nullable=True),
    sa.Column('model_norm', sa.String(length=128), nullable=True),
    sa.Column('model_relaxed', sa.String(length=128), nullable=True),
    sa.Column('upc', sa.String(length=32), nullable=True),
    sa.Column('gtin14', sa.String(length=14), nullable=True),
    sa.Column('serial', sa.String(length=120), nullable=True),
    sa.Column('purchase_date', sa.Date(), nullable=True),
    sa.Column('category', sa.String(length=120), nullable=True),
    sa.Column('image_ref', sa.Text(), nullable=True),
    sa.Column('image_sha256', sa.String(length=64), nullable=True),
    sa.Column('opt_in', sa.Boolean(), nullable=False),
    sa.Column('is_synthetic', sa.Boolean(), nullable=False),
    sa.Column('revision', sa.Integer(), nullable=False),
    sa.Column('index_status', sa.String(length=32), nullable=False),
    sa.Column('indexed_revision', sa.Integer(), nullable=True),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_inventory_items_gtin14', 'inventory_items', ['gtin14'], unique=False)
    op.create_index('ix_inventory_items_model_norm', 'inventory_items', ['model_norm'], unique=False)
    op.create_index('ix_inventory_items_user_created', 'inventory_items', ['user_id', 'created_at', 'id'], unique=False)
    op.create_table('recall_products',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('recall_id', sa.UUID(), nullable=False),
    sa.Column('stable_key', sa.String(length=128), nullable=False),
    sa.Column('name', sa.Text(), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('category', sa.Text(), nullable=True),
    sa.Column('category_id', sa.String(length=32), nullable=True),
    sa.Column('brand', sa.Text(), nullable=True),
    sa.Column('brand_norm', sa.String(length=128), nullable=True),
    sa.Column('brand_provenance', sa.String(length=32), nullable=True),
    sa.Column('model_text', sa.Text(), nullable=False),
    sa.Column('units', sa.Text(), nullable=True),
    sa.Column('is_notice_fallback', sa.Boolean(), nullable=False),
    sa.Column('retrieval_text', sa.Text(), nullable=False),
    sa.Column('revision', sa.Integer(), nullable=False),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.Column('indexed_revision', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['recall_id'], ['recalls.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('recall_id', 'stable_key', name='uq_recall_products_recall_stable_key')
    )
    op.create_index('ix_recall_products_brand_norm', 'recall_products', ['brand_norm'], unique=False)
    op.create_index('ix_recall_products_recall_id', 'recall_products', ['recall_id'], unique=False)
    op.create_table('recall_versions',
    sa.Column('recall_id', sa.UUID(), nullable=False),
    sa.Column('revision', sa.Integer(), nullable=False),
    sa.Column('source_hash', sa.String(length=64), nullable=False),
    sa.Column('raw_ref', sa.Text(), nullable=False),
    sa.Column('normalized', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('ingestion_run_id', sa.UUID(), nullable=True),
    sa.Column('recorded_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['recall_id'], ['recalls.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('recall_id', 'revision')
    )
    op.create_table('sessions',
    sa.Column('token_hash', sa.String(length=64), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('token_hash')
    )
    op.create_index('ix_sessions_user_id', 'sessions', ['user_id'], unique=False)
    op.create_table('matches',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('item_id', sa.UUID(), nullable=False),
    sa.Column('product_id', sa.UUID(), nullable=False),
    sa.Column('recall_id', sa.UUID(), nullable=False),
    sa.Column('recall_revision', sa.Integer(), nullable=False),
    sa.Column('item_revision', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=32), nullable=False),
    sa.Column('direction', sa.String(length=16), nullable=False),
    sa.Column('candidate_strength', sa.String(length=32), nullable=False),
    sa.Column('criteria_signature', sa.String(length=64), nullable=False),
    sa.Column('evidence_json', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('retrieval_trace_json', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('superseded_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['item_id'], ['inventory_items.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['product_id'], ['recall_products.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['recall_id'], ['recalls.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('item_id', 'product_id', 'recall_revision', 'item_revision', name='uq_matches_item_product_revisions')
    )
    op.create_index('ix_matches_item_id', 'matches', ['item_id'], unique=False)
    op.create_table('recall_identifiers',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('product_id', sa.UUID(), nullable=False),
    sa.Column('kind', sa.String(length=16), nullable=False),
    sa.Column('raw_value', sa.Text(), nullable=False),
    sa.Column('normalized_value', sa.String(length=128), nullable=False),
    sa.Column('relaxed_value', sa.String(length=128), nullable=False),
    sa.Column('gtin14', sa.String(length=14), nullable=True),
    sa.Column('evidence_text', sa.Text(), nullable=False),
    sa.Column('provenance', sa.String(length=32), nullable=False),
    sa.Column('trust', sa.String(length=32), nullable=False),
    sa.Column('association', sa.String(length=16), nullable=False),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.ForeignKeyConstraint(['product_id'], ['recall_products.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('product_id', 'kind', 'normalized_value', name='uq_recall_identifiers_product_kind_value')
    )
    op.create_index('ix_recall_identifiers_kind_normalized', 'recall_identifiers', ['kind', 'normalized_value'], unique=False)
    op.create_index('ix_recall_identifiers_kind_relaxed', 'recall_identifiers', ['kind', 'relaxed_value'], unique=False)
    op.create_table('recall_images',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('recall_id', sa.UUID(), nullable=False),
    sa.Column('product_id', sa.UUID(), nullable=True),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('source_url', sa.Text(), nullable=False),
    sa.Column('caption', sa.Text(), nullable=False),
    sa.Column('sha256', sa.String(length=64), nullable=True),
    sa.Column('local_ref', sa.Text(), nullable=True),
    sa.Column('width', sa.Integer(), nullable=True),
    sa.Column('height', sa.Integer(), nullable=True),
    sa.Column('association_status', sa.String(length=32), nullable=False),
    sa.Column('fetch_status', sa.String(length=32), nullable=False),
    sa.Column('fetch_error', sa.Text(), nullable=True),
    sa.Column('revision', sa.Integer(), nullable=False),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.Column('indexed_revision', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['product_id'], ['recall_products.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['recall_id'], ['recalls.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('recall_id', 'source_url', name='uq_recall_images_recall_url')
    )
    op.create_index('ix_recall_images_recall_id', 'recall_images', ['recall_id'], unique=False)
    op.create_index('ix_recall_images_sha256', 'recall_images', ['sha256'], unique=False)
    op.create_table('recall_rules',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('product_id', sa.UUID(), nullable=False),
    sa.Column('group_id', sa.String(length=64), nullable=False),
    sa.Column('kind', sa.String(length=32), nullable=False),
    sa.Column('operator', sa.String(length=32), nullable=False),
    sa.Column('value_json', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('required', sa.Boolean(), nullable=False),
    sa.Column('source_excerpt', sa.Text(), nullable=False),
    sa.Column('source_url', sa.Text(), nullable=True),
    sa.Column('provenance', sa.String(length=32), nullable=False),
    sa.Column('review_status', sa.String(length=32), nullable=False),
    sa.Column('coverage_complete', sa.Boolean(), nullable=False),
    sa.Column('revision', sa.Integer(), nullable=False),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.ForeignKeyConstraint(['product_id'], ['recall_products.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_recall_rules_product_id', 'recall_rules', ['product_id'], unique=False)
    op.create_table('notifications',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('match_id', sa.UUID(), nullable=False),
    sa.Column('item_id', sa.UUID(), nullable=False),
    sa.Column('recall_id', sa.UUID(), nullable=False),
    sa.Column('dedupe_key', sa.String(length=64), nullable=False),
    sa.Column('status', sa.String(length=32), nullable=False),
    sa.Column('read_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('superseded_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['item_id'], ['inventory_items.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['match_id'], ['matches.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['recall_id'], ['recalls.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('dedupe_key')
    )
    op.create_index('ix_notifications_user_created', 'notifications', ['user_id', 'created_at', 'id'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_notifications_user_created', table_name='notifications')
    op.drop_table('notifications')
    op.drop_index('ix_recall_rules_product_id', table_name='recall_rules')
    op.drop_table('recall_rules')
    op.drop_index('ix_recall_images_sha256', table_name='recall_images')
    op.drop_index('ix_recall_images_recall_id', table_name='recall_images')
    op.drop_table('recall_images')
    op.drop_index('ix_recall_identifiers_kind_relaxed', table_name='recall_identifiers')
    op.drop_index('ix_recall_identifiers_kind_normalized', table_name='recall_identifiers')
    op.drop_table('recall_identifiers')
    op.drop_index('ix_matches_item_id', table_name='matches')
    op.drop_table('matches')
    op.drop_index('ix_sessions_user_id', table_name='sessions')
    op.drop_table('sessions')
    op.drop_table('recall_versions')
    op.drop_index('ix_recall_products_recall_id', table_name='recall_products')
    op.drop_index('ix_recall_products_brand_norm', table_name='recall_products')
    op.drop_table('recall_products')
    op.drop_index('ix_inventory_items_user_created', table_name='inventory_items')
    op.drop_index('ix_inventory_items_model_norm', table_name='inventory_items')
    op.drop_index('ix_inventory_items_gtin14', table_name='inventory_items')
    op.drop_table('inventory_items')
    op.drop_table('ingestion_quarantine')
    op.drop_table('users')
    op.drop_index('ix_recalls_recall_date', table_name='recalls')
    op.drop_index('ix_recalls_last_publish_date', table_name='recalls')
    op.drop_table('recalls')
    op.drop_index('ix_jobs_claimable', table_name='jobs', postgresql_where=sa.text("status IN ('pending', 'running')"))
    op.drop_table('jobs')
    op.drop_table('ingestion_runs')
    op.drop_table('image_embedding_cache')
    op.drop_table('evaluation_runs')
