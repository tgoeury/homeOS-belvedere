"""Tests de modules/callbacks.py : rien n'est calculé pour une page non affichée."""
from unittest.mock import MagicMock, patch

import pytest
from dash import no_update
from dash.exceptions import PreventUpdate

from modules import callbacks as cb
from modules import timer_service


@pytest.fixture(autouse=True)
def _clean():
    timer_service._timers.clear()
    cb._chatbot_probe = (0.0, False)
    yield
    timer_service._timers.clear()


class TestTimers:
    def test_slows_down_then_stays_quiet_without_timer(self):
        out = cb.update_timer_list(0, None, cb.CFG.INTERVAL_MINUTEURS_MS)
        assert out[-1] == cb._TIMERS_IDLE_MS
        with pytest.raises(PreventUpdate):
            cb.update_timer_list(1, None, cb._TIMERS_IDLE_MS)

    def test_speeds_up_with_a_timer(self):
        timer_service.start_timer("Pâtes", 60)
        out = cb.update_timer_list(1, None, cb._TIMERS_IDLE_MS)
        assert out[-1] == cb.CFG.INTERVAL_MINUTEURS_MS
        assert cb.update_timer_list(2, None, cb.CFG.INTERVAL_MINUTEURS_MS)[-1] is no_update

    def test_last_deletion_clears_the_list(self):
        """Dernier minuteur supprimé : l'intervalle est encore rapide, la liste est vidée."""
        out = cb.update_timer_list(3, 1, cb.CFG.INTERVAL_MINUTEURS_MS)
        assert "AUCUN MINUTEUR" in out[0].children and out[3] == []


class TestActivePageOnly:
    @pytest.mark.parametrize("page", ["accueil", "musique"])
    def test_system_page_not_computed_elsewhere(self, page):
        with patch.object(cb.anomaly_engine, "get_scores") as scores, pytest.raises(PreventUpdate):
            cb.update_system(0, page)
        assert not scores.called

    def test_system_page(self):
        with patch.object(cb.anomaly_engine, "get_scores", return_value=None), \
             patch.object(cb, "check_systemctl", return_value="active"):
            assert len(cb.update_system(0, "systeme")) == 12

    def test_sensors_only_on_home_and_sensor_pages(self):
        with pytest.raises(PreventUpdate):
            cb.update_sensors(0, "musique")
        cb.update_sensors(0, "accueil")
        cb.update_sensors(0, "capteurs")


def test_chatbot_probe_is_cached():
    with patch.object(cb.requests, "get", return_value=MagicMock(status_code=200)) as get:
        cb.update_chatbot_badges(0)
        cb.update_chatbot_badges(1)
        assert cb._chatbot_reachable() is True
    assert get.call_count == 1


def test_chatbot_unreachable():
    with patch.object(cb.requests, "get", side_effect=cb.requests.ConnectionError):
        assert cb._chatbot_reachable() is False


def test_boot_time_sent_once():
    boot = cb.update_badges(0, None)[-1]
    assert isinstance(boot, int)
    assert cb.update_badges(1, boot)[-1] is no_update
