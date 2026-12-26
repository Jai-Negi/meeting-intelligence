"""Server wording the frontend reads. The frontend matches these phrases to choose what to show,
so changing one here means changing frontend/app/_lib/partial.ts or upload-store.ts too."""

import pytest

from app.api.routes_meetings import FLAG_CHECK_FAILED_MESSAGE, FLAG_SAVE_FAILED_MESSAGE
from app.tools.validators import UploadValidationError, validate_upload_name


def test_the_flag_check_messages_start_the_way_the_results_page_expects():
    # partial.ts: /^flag checks could not (?:run|be saved):[^;]*$/
    assert FLAG_CHECK_FAILED_MESSAGE.startswith("flag checks could not run: ")
    assert FLAG_SAVE_FAILED_MESSAGE.startswith("flag checks could not be saved: ")
    assert ";" not in FLAG_CHECK_FAILED_MESSAGE + FLAG_SAVE_FAILED_MESSAGE


def test_a_type_refusal_says_unsupported_file_type_as_the_upload_panel_expects():
    # upload-store.ts isFormatRefusal: /unsupported file type/i
    with pytest.raises(UploadValidationError, match="unsupported file type"):
        validate_upload_name("notes.txt", [".mp3"])
