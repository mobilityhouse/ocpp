import json
from unittest.mock import AsyncMock

import pytest

from ocpp.messages import Call, CallResult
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
async def test_data_transfer_keeps_vendor_data_on_call_and_result(base_central_system):
    """The vendor-defined `data` of DataTransfer is sent and received as is:
    its keys are not translated between snake_case and camelCase (#798)."""
    vendor_data = {"socket": "/run/example.sock", "my_socket": {"soc_limit": 80}}
    base_central_system._send = AsyncMock()
    base_central_system._get_specific_response = AsyncMock(
        return_value=CallResult(
            unique_id="1337",
            action=Action.data_transfer,
            payload={"status": "Accepted", "data": {"chargerId": 7, "max_kw": 22}},
        )
    )

    result = await base_central_system.call(
        call.DataTransfer(vendor_id="ExampleVendor", message_id="M", data=vendor_data)
    )

    sent = json.loads(base_central_system._send.call_args.args[0])
    assert sent[3] == {
        "vendorId": "ExampleVendor",
        "messageId": "M",
        "data": {"socket": "/run/example.sock", "my_socket": {"soc_limit": 80}},
    }
    assert result.data == {"chargerId": 7, "max_kw": 22}


@pytest.mark.asyncio
async def test_data_transfer_keeps_vendor_data_when_handling_a_call(
    base_central_system,
):
    """A routed DataTransfer reaches the handler, and its response leaves, with
    the vendor-defined `data` unchanged (#798)."""

    @on(Action.data_transfer)
    def on_data_transfer(vendor_id, data=None, **kwargs):
        assert vendor_id == "ExampleVendor"
        assert data == {"chargerId": 7, "nested": {"socket": "/a"}}
        return call_result.DataTransfer(
            status="Accepted", data={"my_socket": "/b", "socTarget": 80}
        )

    setattr(base_central_system, "on_data_transfer", on_data_transfer)
    base_central_system.route_map = create_route_map(base_central_system)

    await base_central_system.route_message(
        Call(
            unique_id="1",
            action=Action.data_transfer,
            payload={
                "vendorId": "ExampleVendor",
                "data": {"chargerId": 7, "nested": {"socket": "/a"}},
            },
        ).to_json()
    )

    sent = json.loads(base_central_system._connection.send.call_args.args[0])
    assert sent[2] == {
        "status": "Accepted",
        "data": {"my_socket": "/b", "socTarget": 80},
    }
