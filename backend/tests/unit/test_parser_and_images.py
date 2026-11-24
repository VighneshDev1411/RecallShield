import io

import pytest
from PIL import Image

from app.embeddings.image_input import ImageRejected, prepare_image
from app.ingestion.curated import CuratedCatalog, CuratedFixtureError
from app.ingestion.identity import recall_uuid
from app.ingestion.parser import QuarantineError, parse_cpsc_record
from app.models.domain import IdentifierTrust, ImageAssociation


def record(**overrides):
    base = {
        "RecallID": 10311,
        "RecallNumber": "25338",
        "RecallDate": "2025-06-12T00:00:00",
        "LastPublishDate": "2025-06-12T00:00:00",
        "Title": "Anker Power Banks Recalled",
        "Description": "This recall involves Anker PowerCore 10000 power banks with model number A1263.",
        "URL": "https://www.cpsc.gov/Recalls/2025/Anker",
        "Products": [{"Name": "Anker PowerCore 10000", "Description": "", "Model": "", "Type": "", "CategoryID": ""}],
        "Images": [
            {"URL": "https://www.cpsc.gov/s3fs-public/A1263-1.jpg", "Caption": "Recalled Anker A1263 power bank"}
        ],
        "ProductUPCs": [],
        "Hazards": [{"Name": "Fire hazard."}],
        "Remedies": [{"Name": "Replace."}],
    }
    base.update(overrides)
    return base


def test_parses_real_shape_and_extracts_unreviewed_model():
    parsed = parse_cpsc_record(record())
    assert parsed.source_id == "10311"
    assert parsed.recall_date.isoformat() == "2025-06-12"
    models = [i for i in parsed.products[0].identifiers if i.kind == "model"]
    assert [m.normalized_value for m in models] == ["A1263"]
    assert models[0].trust == IdentifierTrust.UNREVIEWED


def test_null_arrays_are_treated_as_empty():
    parsed = parse_cpsc_record(record(Images=None, Hazards=None, ProductUPCs=None))
    assert parsed.images == []
    assert parsed.hazard_summary == ""


def test_missing_products_creates_flagged_notice_fallback():
    parsed = parse_cpsc_record(record(Products=[]))
    assert len(parsed.products) == 1
    assert parsed.products[0].is_notice_fallback
    assert "products_missing_notice_fallback" in parsed.warnings


def test_missing_identity_is_quarantined():
    with pytest.raises(QuarantineError):
        parse_cpsc_record(record(RecallID=None, RecallNumber=None))


def test_non_array_products_is_quarantined():
    with pytest.raises(QuarantineError):
        parse_cpsc_record(record(Products="oops"))


def test_missing_title_is_quarantined():
    with pytest.raises(QuarantineError):
        parse_cpsc_record(record(Title="  "))


def test_suspicious_notice_url_is_rejected():
    parsed = parse_cpsc_record(record(URL="http://evil.example.com/recall"))
    assert parsed.source_url is None
    assert "notice_url_rejected" in parsed.warnings


def test_non_cpsc_image_hosts_are_dropped():
    parsed = parse_cpsc_record(record(Images=[{"URL": "https://example.com/x.jpg", "Caption": ""}]))
    assert parsed.images == []


def test_caption_naming_model_marks_image_product_exact():
    parsed = parse_cpsc_record(record())
    assert parsed.images[0].association == ImageAssociation.PRODUCT_EXACT


def test_generic_caption_is_notice_shared():
    parsed = parse_cpsc_record(record(Images=[{"URL": "https://www.cpsc.gov/a.jpg", "Caption": "Recalled power bank"}]))
    assert parsed.images[0].association == ImageAssociation.NOTICE_SHARED


def test_source_hash_and_identity_are_deterministic():
    first, second = parse_cpsc_record(record()), parse_cpsc_record(record())
    assert first.source_hash == second.source_hash
    assert first.products[0].stable_key == second.products[0].stable_key
    assert recall_uuid("cpsc", "10311", "25338") == recall_uuid("cpsc", "10311", None)


def test_content_change_changes_source_hash():
    assert parse_cpsc_record(record()).source_hash != parse_cpsc_record(record(Title="Changed")).source_hash


def test_whitespace_only_differences_do_not_change_hash():
    assert (
        parse_cpsc_record(record(Title="Anker  Power Banks Recalled ")).source_hash
        == parse_cpsc_record(record()).source_hash
    )


def test_structured_upc_on_single_product_is_trusted_structure():
    parsed = parse_cpsc_record(record(ProductUPCs=[{"UPC": "840147407689"}]))
    gtins = [i for i in parsed.products[0].identifiers if i.kind == "gtin"]
    assert gtins[0].trust == IdentifierTrust.STRUCTURED
    assert gtins[0].gtin14 == "00840147407689"


def test_multi_product_notice_marks_upcs_ambiguous():
    products = [
        {"Name": "Blue", "Description": "", "Model": "", "Type": "", "CategoryID": ""},
        {"Name": "Red", "Description": "", "Model": "", "Type": "", "CategoryID": ""},
    ]
    parsed = parse_cpsc_record(record(Products=products, ProductUPCs=[{"UPC": "840147407689"}]))
    for product in parsed.products:
        gtin = next(i for i in product.identifiers if i.kind == "gtin")
        assert gtin.trust == IdentifierTrust.AMBIGUOUS
        assert gtin.association == "notice"


def png_bytes(size=(64, 48), mode="RGB") -> bytes:
    buffer = io.BytesIO()
    Image.new(mode, size, (200, 10, 10)).save(buffer, format="PNG")
    return buffer.getvalue()


def test_accepts_png_and_converts_to_rgb():
    prepared = prepare_image(png_bytes(mode="RGBA"), max_bytes=10_000_000, max_megapixels=25)
    assert prepared.image.mode == "RGB"
    assert prepared.mime == "image/png"


def test_rejects_unsupported_signature():
    with pytest.raises(ImageRejected) as error:
        prepare_image(b"GIF89a" + b"0" * 100, max_bytes=10_000_000, max_megapixels=25)
    assert error.value.code == "unsupported_media"


def test_rejects_oversized_file():
    with pytest.raises(ImageRejected) as error:
        prepare_image(png_bytes(), max_bytes=10, max_megapixels=25)
    assert error.value.code == "too_large"


def test_rejects_too_many_pixels():
    with pytest.raises(ImageRejected) as error:
        prepare_image(png_bytes(size=(3000, 3000)), max_bytes=50_000_000, max_megapixels=5)
    assert error.value.code == "too_many_pixels"


def test_rejects_corrupt_png():
    data = png_bytes()
    with pytest.raises(ImageRejected) as error:
        prepare_image(data[:40], max_bytes=10_000_000, max_megapixels=25)
    assert error.value.code == "corrupt_image"


def test_rejects_animated_webp():
    frames = [Image.new("RGB", (20, 20), color) for color in ((255, 0, 0), (0, 255, 0))]
    buffer = io.BytesIO()
    frames[0].save(buffer, format="WEBP", save_all=True, append_images=frames[1:], duration=100, loop=0)
    with pytest.raises(ImageRejected) as error:
        prepare_image(buffer.getvalue(), max_bytes=10_000_000, max_megapixels=25)
    assert error.value.code == "animated"


def test_clean_bytes_strip_exif_metadata():
    image = Image.new("RGB", (32, 32), (1, 2, 3))
    exif = Image.Exif()
    exif[0x010F] = "SyntheticCameraMaker"
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", exif=exif)
    prepared = prepare_image(buffer.getvalue(), max_bytes=10_000_000, max_megapixels=25)
    assert b"SyntheticCameraMaker" in buffer.getvalue()
    assert b"SyntheticCameraMaker" not in prepared.clean_bytes


def test_curated_excerpt_must_exist_in_source(tmp_path):
    (tmp_path / "rules.yaml").write_text(
        "notices:\n"
        "  - source_id: '10311'\n"
        "    products:\n"
        "      - match_index: 0\n"
        "        groups:\n"
        "          - group_id: g\n"
        "            rules:\n"
        "              - kind: model_in\n"
        "                value: {models: [A1263]}\n"
        "                excerpt: This sentence is not in the notice.\n"
    )
    catalog = CuratedCatalog.load(tmp_path)
    notice = catalog.for_source_id("10311")
    assert notice is not None
    with pytest.raises(CuratedFixtureError):
        notice.validate_against(parse_cpsc_record(record()))


def test_curated_excerpt_present_in_source_validates(tmp_path):
    (tmp_path / "rules.yaml").write_text(
        "notices:\n"
        "  - source_id: '10311'\n"
        "    products:\n"
        "      - match_index: 0\n"
        "        groups:\n"
        "          - group_id: g\n"
        "            rules:\n"
        "              - kind: model_in\n"
        "                value: {models: [A1263]}\n"
        "                excerpt: power banks with model number A1263.\n"
    )
    CuratedCatalog.load(tmp_path).for_source_id("10311").validate_against(parse_cpsc_record(record()))
