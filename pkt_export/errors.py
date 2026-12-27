"""Errors for Packet Tracer export."""

class PktExportError(Exception):
    code = "export_error"
    def __init__(self, message, *, details=None):
        super().__init__(message)
        self.message = message
        self.details = details or {}

class UnsupportedDeviceModel(PktExportError):
    code = "unsupported_device_model"

class MissingInterface(PktExportError):
    code = "missing_interface"

class InvalidCableType(PktExportError):
    code = "invalid_cable_type"

class InvalidDeviceReference(PktExportError):
    code = "invalid_device_reference"

class MissingCliConfiguration(PktExportError):
    code = "missing_cli_configuration"

class InvalidEndpointAddressing(PktExportError):
    code = "invalid_endpoint_addressing"

class InvalidPhysicalWorkspace(PktExportError):
    code = "invalid_physical_workspace"

class PacketTracerEncodingError(PktExportError):
    code = "pkt_encoding_error"

class PacketTracerIntegrityError(PktExportError):
    code = "pkt_integrity_error"

class MissingPythonRuntime(PktExportError):
    code = "missing_python_runtime"

class MissingToolkitDependency(PktExportError):
    code = "missing_toolkit_dependency"

class ProjectValidationError(PktExportError):
    code = "project_validation_error"
