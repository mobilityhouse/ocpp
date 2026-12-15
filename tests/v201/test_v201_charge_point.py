import json
from unittest.mock import AsyncMock

import pytest

from ocpp.messages import CallResult
from ocpp.routing import after, create_route_map, on
from ocpp.v201 import call, call_result
from ocpp.v201.enums import Action


@pytest.mark.asyncio
async def test_route_message_with_existing_route(
    base_central_system, boot_notification_call
):
    """Test if the correct handler is called when routing a message.
    Also test if payload of request is injected correctly in handler.

    """

    @on(Action.boot_notification)
    def on_boot_notification(reason, charging_station, **kwargs):
        assert reason == "PowerUp"
        assert charging_station == {
            "vendor_name": "ICU Eve Mini",
            "firmware_version": "#1:3.4.0-2990#N:217H;1.0-223",
            "model": "ICU Eve Mini",
        }

        return call_result.BootNotification(
            current_time="2018-05-29T17:37:05.495259",
            interval=350,
            status="Accepted",
        )

    @after(Action.boot_notification)
    def after_boot_notification(reason, charging_station, **kwargs):
        assert reason == "PowerUp"
        assert charging_station == {
            "vendor_name": "ICU Eve Mini",
            "firmware_version": "#1:3.4.0-2990#N:217H;1.0-223",
            "model": "ICU Eve Mini",
        }

    setattr(base_central_system, "on_boot_notification", on_boot_notification)
    setattr(base_central_system, "after_boot_notification", after_boot_notification)
    base_central_system.route_map = create_route_map(base_central_system)

    await base_central_system.route_message(boot_notification_call)
    base_central_system._connection.send.assert_called_once_with(
        json.dumps(
            [
                3,
                "1",
                {
                    "currentTime": "2018-05-29T17:37:05.495259",
                    "interval": 350,
                    "status": "Accepted",
                },
            ],
            separators=(",", ":"),
        )
    )


@pytest.mark.asyncio
async def test_route_message_with_no_route(base_central_system, heartbeat_call):
    """
    Test that a CALLERROR is sent back, reporting that no handler is
    registred for it.

    """
    # Empty the route map
    base_central_system.route_map = {}

    await base_central_system.route_message(heartbeat_call)
    base_central_system._connection.send.assert_called_once_with(
        json.dumps(
            [
                4,
                1,
                "NotImplemented",
                "Request Action is recognized but not supported by the receiver",
                {"cause": "No handler for Heartbeat registered."},
            ],
            separators=(",", ":"),
        )
    )


@pytest.mark.asyncio
async def test_call_with_unique_id_should_return_same_id(
    mock_boot_request, mock_base_central_system
):

    expected_unique_id = "12345"
    # Call the method being tested with a unique_id as a parameter
    await mock_base_central_system.call(mock_boot_request, unique_id=expected_unique_id)
    (
        actual_unique_id,
        _,
    ) = mock_base_central_system._get_specific_response.call_args_list[0][0]

    # Check the actual unique id is equals to the one passed to the call method
    assert actual_unique_id == expected_unique_id


@pytest.mark.asyncio
async def test_call_without_unique_id_should_return_a_random_value(
    mock_boot_request, mock_base_central_system
):

    expected_unique_id = str(mock_base_central_system._unique_id_generator())

    # Call the method being tested without passing a unique_id as a parameter
    await mock_base_central_system.call(mock_boot_request)

    (
        actual_unique_id,
        _,
    ) = mock_base_central_system._get_specific_response.call_args_list[0][0]
    # Check the actual unique id is equals to the one internally generated
    assert actual_unique_id == expected_unique_id


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "request_payload, expected",
    [
        (
            call.DataTransfer(vendor_id="v", data=[1, "two", True, None, {}]),
            {"vendorId": "v", "data": [1, "two", True, None, {}]},
        ),
        (
            call.DataTransfer(vendor_id="v", data={"a": 1, "b": None}),
            {"vendorId": "v", "data": {"a": 1, "b": None}},
        ),
        (
            call.Heartbeat(custom_data={"vendorId": "v", "note": None}),
            {"customData": {"vendorId": "v", "note": None}},
        ),
        (
            call.DataTransfer(vendor_id="v", message_id=None),
            {"vendorId": "v"},
        ),
    ],
)
async def test_call_keeps_json_null_inside_values(
    base_central_system, request_payload, expected
):
    """A None inside a dict or list given by the application is a JSON null
    and is sent; an optional field that is None is not set and is left out.
    The OCA 2.0.1 schemas give the DataTransfer data no type and let
    customData have members of any type.
    """
    base_central_system._send = AsyncMock()
    base_central_system._get_specific_response = AsyncMock(
        return_value=CallResult(
            unique_id="1337",
            action="",
            payload=(
                {"currentTime": "2026-01-01T00:00:00Z"}
                if isinstance(request_payload, call.Heartbeat)
                else {"status": "Accepted"}
            ),
        )
    )

    await base_central_system.call(
        request_payload, unique_id="1337", skip_schema_validation=True
    )

    sent = json.loads(base_central_system._send.call_args.args[0])
    assert sent[3] == expected


@pytest.mark.asyncio
async def test_answer_keeps_json_null_inside_values(base_central_system):
    @on(Action.data_transfer)
    def on_data_transfer(vendor_id, **kwargs):
        return call_result.DataTransfer(
            status="Accepted", data=[1, "two", True, None, {}], status_info=None
        )

    setattr(base_central_system, "on_data_transfer", on_data_transfer)
    base_central_system.route_map = create_route_map(base_central_system)

    await base_central_system.route_message('[2,"1","DataTransfer",{"vendorId":"v"}]')

    sent = json.loads(base_central_system._connection.send.call_args.args[0])
    assert sent == [3, "1", {"status": "Accepted", "data": [1, "two", True, None, {}]}]
