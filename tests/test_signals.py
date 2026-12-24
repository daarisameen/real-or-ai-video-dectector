from realorai.media import VideoInfo, probe
from realorai.signals import generator_tags, read_signals, scan_bytes
from tests.conftest import make_video


def test_generator_names_match_whole_words_only():
    found = generator_tags({"encoder": "Lavf60", "comment": "Made with Sora by OpenAI", "title": "Soraya at the beach"})
    assert [(f["tag"], f["name"]) for f in found] == [("comment", "sora")]
    assert generator_tags({"software": "Google Veo 3"})[0]["name"] == "veo"
    assert generator_tags({"title": "Developer vlog"}) == []


def test_c2pa_markers_and_ai_source_type():
    assert scan_bytes(b"....") == (False, [])
    assert scan_bytes(b"xx c2pa.actions yy") == (True, [])
    credentials, named = scan_bytes(
        b"c2pa.claim http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia"
    )
    assert credentials and named == ["trainedAlgorithmicMedia"]
    _, named = scan_bytes(b"c2pa.claim compositeWithTrainedAlgorithmicMedia")
    assert named == ["compositeWithTrainedAlgorithmicMedia"]


def test_a_video_whose_metadata_names_a_generator_declares_ai(tmp_path):
    path = make_video(tmp_path / "gen.mp4", seconds=2, metadata={"comment": "Generated with Kling AI"})
    signals = read_signals(path, probe(path))
    assert signals.declared_ai
    assert "kling" in signals.declared_by[0]


def test_a_plain_video_declares_nothing_and_says_so(sample_video):
    signals = read_signals(sample_video, probe(sample_video))
    assert not signals.declared_ai
    assert any("proves nothing" in note for note in signals.context)
    assert any("short clip" in note for note in signals.context)


def test_context_notes_a_missing_sound_track(tmp_path):
    path = tmp_path / "x.mp4"
    path.write_bytes(b"\0" * 64)
    info = VideoInfo(duration_s=30, width=640, height=360, fps=25, has_audio=False)
    assert "The file has no sound track." in read_signals(path, info).context
