"""v3.0: a diameter label that cannot be built as MULTILEADER leaves no half-built entity behind."""
import ezdxf


def test_failed_multileader_falls_back_to_mtext_and_the_file_stays_readable(tmp_path, monkeypatch):
    from medgas_architect.export import engineer_style as es
    from ezdxf.render import mleader
    doc = ezdxf.new("R2018"); msp = doc.modelspace()
    def boom(self, *a, **k):
        raise ezdxf.DXFValueError("simulated build failure")
    monkeypatch.setattr(mleader.MultiLeaderMTextBuilder, "build", boom)
    kind = es.add_label(msp, "O2    12 mm", (0, 0), (-1, -1), 0.09, "LBL", "Standard")
    assert kind == "mtext"
    p = tmp_path / "o.dxf"; doc.saveas(p)
    types = [e.dxftype() for e in ezdxf.readfile(p).modelspace()]
    assert "MULTILEADER" not in types and "MTEXT" in types
