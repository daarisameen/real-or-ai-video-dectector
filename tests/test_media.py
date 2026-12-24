from realorai import media
from tests.conftest import make_video


def test_probe_reads_the_basics(sample_video):
    info = media.probe(sample_video)
    assert round(info.duration_s) == 4
    assert (info.width, info.height) == (640, 360)
    assert info.has_audio and info.video_codec == "h264"


def test_proxy_and_stills(sample_video, tmp_path):
    info = media.probe(sample_video)
    proxy = media.make_proxy(sample_video, tmp_path / "proxy.mp4", info)
    out = media.probe(proxy)
    assert out.video_codec == "h264" and out.has_audio and out.width <= 960
    times = media.still_times(info.duration_s, 6)
    assert len(times) == 6 and times[0] >= info.duration_s * 0.05 and times[-1] <= info.duration_s * 0.95
    still = media.extract_still(sample_video, tmp_path / "s.jpg", times[2])
    assert still.read_bytes()[:2] == b"\xff\xd8"


def test_large_video_is_scaled_down(tmp_path):
    path = make_video(tmp_path / "big.mp4", seconds=1.5, size="1920x1080", audio=False)
    info = media.probe(path)
    proxy = media.probe(media.make_proxy(path, tmp_path / "p.mp4", info))
    assert proxy.width == 960 and not proxy.has_audio


def test_still_times_edge_cases():
    assert media.still_times(0, 6) == []
    assert media.still_times(10, 1) == [5.0]


def test_proxy_leaves_the_metadata_out(tmp_path):
    path = make_video(
        tmp_path / "tagged.mp4", seconds=1.5, metadata={"comment": "Generated with Kling AI", "title": "Holiday"}
    )
    assert "comment" in media.probe(path).tags
    proxy = media.probe(media.make_proxy(path, tmp_path / "p.mp4", media.probe(path)))
    assert "comment" not in proxy.tags and "title" not in proxy.tags
