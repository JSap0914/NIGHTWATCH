"""
NIGHTWATCH Meteor Tracking Orchestrator Integration Tests

Tests the wiring between MeteorTrackingService, Orchestrator, and ToolExecutor.
Verifies that meteor tools are properly registered and execute correctly.

presa-nightwatch. velmu-test.
"""

import asyncio
import pytest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from nightwatch.orchestrator import (
    Orchestrator,
    ServiceRegistry,
    ServiceStatus,
    EventType,
    MeteorServiceProtocol,
)
from nightwatch.config import NightwatchConfig
from nightwatch.tool_executor import ToolExecutor, ToolStatus

from services.meteor_tracking.meteor_service import (
    MeteorTrackingService,
    MeteorConfig,
)
from services.meteor_tracking.fireball_client import Fireball
from services.meteor_tracking.shower_calendar import ShowerCalendar
from services.meteor_tracking.hopi_circles import generate_hopi_circles
from services.meteor_tracking.watch_manager import WatchManager, WatchIntensity


# =============================================================================
# Mock Meteor Service
# =============================================================================


class MockMeteorService:
    """Mock meteor tracking service for testing orchestrator wiring."""

    def __init__(self):
        self.is_running = False
        self._start_called = False
        self._stop_called = False
        self._watches = []
        self._check_count = 0

    async def start(self):
        self._start_called = True
        self.is_running = True

    async def stop(self):
        self._stop_called = True
        self.is_running = False

    async def add_watch(self, text: str) -> str:
        self._watches.append(text)
        return f"Watch window created: test-{len(self._watches)}\n\nnightwatch-wak.\npresa-sky."

    async def get_status(self) -> str:
        return (
            "nightwatch-status.\n"
            f"watch-windows-active: {len(self._watches)}\n"
            f"fireballs-known: 0\n"
            "es-home-nightwatch.\n"
            "presa-when-called."
        )

    async def get_shower_info(self, shower_name=None) -> str:
        if shower_name:
            return f"Meteor Shower: {shower_name}\nPeak: 2026-08-12\nZHR: 100"
        return "Upcoming meteor showers:\n  Lyrids: 2026-04-21\n  Eta Aquariids: 2026-05-05"

    async def check_now(self) -> str:
        self._check_count += 1
        return f"Check complete. 0 fireballs tracked."

    def get_active_windows(self):
        return []

    def cleanup_expired(self):
        pass


# =============================================================================
# Helper: Create configured orchestrator
# =============================================================================


def create_test_orchestrator():
    """Create an orchestrator with default config for testing."""
    config = NightwatchConfig()
    return Orchestrator(config)


# =============================================================================
# Orchestrator Registration Tests
# =============================================================================


class TestMeteorOrchestratorWiring:
    """Test meteor service registration with orchestrator."""

    def test_register_meteor_service(self):
        """Test registering the meteor service."""
        orch = create_test_orchestrator()
        mock_service = MockMeteorService()

        orch.register_meteor(mock_service)

        assert orch.meteor is not None
        assert orch.meteor is mock_service

    def test_register_meteor_not_required(self):
        """Test meteor is registered as non-required by default."""
        orch = create_test_orchestrator()
        mock_service = MockMeteorService()

        orch.register_meteor(mock_service)

        required = orch.registry.get_required_services()
        assert "meteor" not in required

    def test_meteor_property_none_when_not_registered(self):
        """Test meteor property returns None when not registered."""
        orch = create_test_orchestrator()
        assert orch.meteor is None

    @pytest.mark.asyncio
    async def test_orchestrator_starts_meteor_service(self):
        """Test that orchestrator starts the meteor service."""
        orch = create_test_orchestrator()
        mock_service = MockMeteorService()
        orch.register_meteor(mock_service)

        await orch.start()

        assert mock_service._start_called
        assert mock_service.is_running
        status = orch.registry.get_status("meteor")
        assert status == ServiceStatus.RUNNING

        await orch.shutdown()

    @pytest.mark.asyncio
    async def test_orchestrator_stops_meteor_service(self):
        """Test that orchestrator stops the meteor service on shutdown."""
        orch = create_test_orchestrator()
        mock_service = MockMeteorService()
        orch.register_meteor(mock_service)

        await orch.start()
        await orch.shutdown()

        assert mock_service._stop_called


# =============================================================================
# Tool Executor Meteor Handler Tests
# =============================================================================


class TestMeteorToolExecutor:
    """Test meteor tool handlers in ToolExecutor."""

    def setup_method(self):
        """Set up test fixtures."""
        self.orch = create_test_orchestrator()
        self.mock_meteor = MockMeteorService()
        self.orch.register_meteor(self.mock_meteor)
        self.executor = ToolExecutor(self.orch)

    @pytest.mark.asyncio
    async def test_meteor_watch_handler(self):
        """Test meteor_watch tool handler."""
        result = await self.executor.execute(
            "meteor_watch",
            {"text": "Watch for Perseids next week from Nevada"}
        )

        assert result.status == ToolStatus.SUCCESS
        assert "Watch window created" in result.message
        assert len(self.mock_meteor._watches) == 1
        assert "Perseids" in self.mock_meteor._watches[0]

    @pytest.mark.asyncio
    async def test_meteor_watch_no_text(self):
        """Test meteor_watch with no text returns error."""
        result = await self.executor.execute("meteor_watch", {})

        assert result.status == ToolStatus.ERROR
        assert "No watch request" in result.error

    @pytest.mark.asyncio
    async def test_meteor_status_handler(self):
        """Test meteor_status tool handler."""
        result = await self.executor.execute("meteor_status", {})

        assert result.status == ToolStatus.SUCCESS
        assert "nightwatch-status" in result.message

    @pytest.mark.asyncio
    async def test_meteor_check_handler(self):
        """Test meteor_check tool handler."""
        result = await self.executor.execute("meteor_check", {})

        assert result.status == ToolStatus.SUCCESS
        assert "Check complete" in result.message
        assert self.mock_meteor._check_count == 1

    @pytest.mark.asyncio
    async def test_meteor_showers_handler(self):
        """Test meteor_showers tool handler."""
        result = await self.executor.execute("meteor_showers", {})

        assert result.status == ToolStatus.SUCCESS
        assert "Upcoming" in result.message or "Lyrids" in result.message

    @pytest.mark.asyncio
    async def test_meteor_shower_info_handler(self):
        """Test meteor_shower_info tool handler for specific shower."""
        result = await self.executor.execute(
            "meteor_shower_info",
            {"shower_name": "Perseids"}
        )

        assert result.status == ToolStatus.SUCCESS
        assert "Perseids" in result.message

    @pytest.mark.asyncio
    async def test_meteor_tools_error_when_no_service(self):
        """Test all meteor tools return error when service not registered."""
        orch = create_test_orchestrator()
        # No meteor service registered
        executor = ToolExecutor(orch)

        tools = [
            ("meteor_watch", {"text": "watch tonight"}),
            ("meteor_status", {}),
            ("meteor_check", {}),
            ("meteor_showers", {}),
            ("meteor_shower_info", {"shower_name": "Perseids"}),
        ]

        for tool_name, params in tools:
            result = await executor.execute(tool_name, params)
            assert result.status == ToolStatus.ERROR, f"{tool_name} should error without service"
            assert "not available" in result.error or "not running" in result.message


# =============================================================================
# Real Service Integration Tests
# =============================================================================


class TestMeteorServiceIntegration:
    """Test real MeteorTrackingService with orchestrator wiring."""

    def test_real_service_registration(self):
        """Test registering the real MeteorTrackingService."""
        orch = create_test_orchestrator()
        config = MeteorConfig(
            cneos_enabled=False,  # Don't hit real APIs in tests
            ams_enabled=False,
        )
        service = MeteorTrackingService(config)

        orch.register_meteor(service)
        assert orch.meteor is service

    @pytest.mark.asyncio
    async def test_real_service_add_watch(self):
        """Test adding a watch via real service through orchestrator."""
        orch = create_test_orchestrator()
        config = MeteorConfig(cneos_enabled=False, ams_enabled=False)
        service = MeteorTrackingService(config)
        orch.register_meteor(service)

        result = await orch.meteor.add_watch("Watch for Perseids in August from Nevada")
        assert "Watch window created" in result
        assert "nightwatch-wak." in result

    @pytest.mark.asyncio
    async def test_real_service_status(self):
        """Test getting status from real service through orchestrator."""
        orch = create_test_orchestrator()
        config = MeteorConfig(cneos_enabled=False, ams_enabled=False)
        service = MeteorTrackingService(config)
        orch.register_meteor(service)

        status = await orch.meteor.get_status()
        assert "nightwatch-status." in status
        assert "es-home-nightwatch." in status

    @pytest.mark.asyncio
    async def test_real_service_shower_info(self):
        """Test getting shower info from real service through orchestrator."""
        orch = create_test_orchestrator()
        config = MeteorConfig(cneos_enabled=False, ams_enabled=False)
        service = MeteorTrackingService(config)
        orch.register_meteor(service)

        info = await orch.meteor.get_shower_info("Perseids")
        assert "Perseids" in info
        assert "ZHR" in info

    @pytest.mark.asyncio
    async def test_tool_executor_with_real_service(self):
        """Test ToolExecutor with real MeteorTrackingService end-to-end."""
        orch = create_test_orchestrator()
        config = MeteorConfig(cneos_enabled=False, ams_enabled=False)
        service = MeteorTrackingService(config)
        orch.register_meteor(service)

        executor = ToolExecutor(orch)

        # Add watch
        result = await executor.execute(
            "meteor_watch",
            {"text": "Watch for Geminids in December alert me"}
        )
        assert result.status == ToolStatus.SUCCESS
        assert "Watch window created" in result.message

        # Check status
        result = await executor.execute("meteor_status", {})
        assert result.status == ToolStatus.SUCCESS
        assert "nightwatch-status" in result.message

        # Get shower info
        result = await executor.execute(
            "meteor_shower_info",
            {"shower_name": "Geminids"}
        )
        assert result.status == ToolStatus.SUCCESS
        assert "Geminids" in result.message
        assert "150" in result.message  # ZHR of Geminids


# =============================================================================
# Event Type Tests
# =============================================================================


class TestMeteorEventTypes:
    """Test meteor event types are properly defined."""

    def test_meteor_event_types_exist(self):
        """Test all meteor event types are defined."""
        assert EventType.METEOR_FIREBALL_DETECTED.value == "meteor_fireball_detected"
        assert EventType.METEOR_WATCH_STARTED.value == "meteor_watch_started"
        assert EventType.METEOR_WATCH_ENDED.value == "meteor_watch_ended"
        assert EventType.METEOR_SHOWER_APPROACHING.value == "meteor_shower_approaching"

    @pytest.mark.asyncio
    async def test_emit_meteor_event(self):
        """Test emitting a meteor event through the orchestrator."""
        orch = create_test_orchestrator()
        events_received = []

        async def listener(event):
            events_received.append(event)

        orch.subscribe(EventType.METEOR_FIREBALL_DETECTED, listener)
        await orch.emit_event(
            EventType.METEOR_FIREBALL_DETECTED,
            source="meteor",
            message="Fireball detected at 39.5N 117.0W",
            data={"lat": 39.5, "lon": -117.0, "magnitude": -8}
        )

        assert len(events_received) == 1
        assert events_received[0].event_type == EventType.METEOR_FIREBALL_DETECTED
        assert events_received[0].data["magnitude"] == -8


# =============================================================================
# Constants Tests
# =============================================================================


class TestMeteorConstants:
    """Test meteor tracking constants are properly defined."""

    def test_meteor_constants_exist(self):
        """Test all meteor constants are defined."""
        from nightwatch.constants import (
            METEOR_MIN_MAGNITUDE,
            METEOR_DEBRIS_MAGNITUDE,
            METEOR_VISIBILITY_ALT_KM,
            HOPI_INITIAL_RADIUS_MI,
            HOPI_EXPANSION_FACTOR,
            HOPI_MAX_RADIUS_MI,
            HOPI_NUM_CIRCLES,
            METEOR_POLL_INTERVAL_SEC,
            METEOR_ALERT_POLL_SEC,
            METEOR_MAX_ALERT_DISTANCE_KM,
        )

        assert METEOR_MIN_MAGNITUDE == -4.0
        assert METEOR_DEBRIS_MAGNITUDE == -8.0
        assert METEOR_VISIBILITY_ALT_KM == 80.0
        assert HOPI_INITIAL_RADIUS_MI == 10.0
        assert HOPI_EXPANSION_FACTOR == 2.0
        assert HOPI_MAX_RADIUS_MI == 100.0
        assert HOPI_NUM_CIRCLES == 5
        assert METEOR_POLL_INTERVAL_SEC == 1800.0
        assert METEOR_ALERT_POLL_SEC == 300.0
        assert METEOR_MAX_ALERT_DISTANCE_KM == 1000.0

    def test_hopi_circles_use_constants(self):
        """Test that Hopi circles work with the constant values."""
        from nightwatch.constants import (
            HOPI_INITIAL_RADIUS_MI,
            HOPI_EXPANSION_FACTOR,
            HOPI_MAX_RADIUS_MI,
            HOPI_NUM_CIRCLES,
        )

        pattern = generate_hopi_circles(
            center_lat=38.9,
            center_lon=-117.4,
            initial_radius_miles=HOPI_INITIAL_RADIUS_MI,
            expansion_factor=HOPI_EXPANSION_FACTOR,
            max_radius_miles=HOPI_MAX_RADIUS_MI,
            num_circles=HOPI_NUM_CIRCLES,
        )

        # 5th circle would be 160mi > max 100mi, so only 4 circles generated
        assert len(pattern.circles) <= HOPI_NUM_CIRCLES
        assert len(pattern.circles) >= 1
        assert pattern.circles[0].radius_miles == HOPI_INITIAL_RADIUS_MI
        assert pattern.max_radius_miles <= HOPI_MAX_RADIUS_MI


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
