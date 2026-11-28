"""Named failures for the agent loop.

Every stop the loop can reach has a class name and a sentence a person can read.
Messages name the gate. They do not include environment values or credentials.
"""


class AgentFailure(Exception):
    """Base class. ``failure_class`` is the class name, stable for traces and evals."""

    def __init__(self, message, next_step=None):
        self.failure_class = type(self).__name__
        self.next_step = next_step
        super().__init__(message)


class FoundryKeyMissing(AgentFailure):
    pass


class FoundryAuthFailed(AgentFailure):
    pass


class FoundryRateLimited(AgentFailure):
    pass


class FoundryServerBusy(AgentFailure):
    pass


class FoundryRequestRejected(AgentFailure):
    pass


class EmptyCompletion(AgentFailure):
    pass


class ModelRetry(AgentFailure):
    """Recorded on the trace when a retry is scheduled. The run continues."""


class ModelNoToolCall(AgentFailure):
    pass


class UnknownTool(AgentFailure):
    pass


class StepBudgetExceeded(AgentFailure):
    pass


class CostBudgetExceeded(AgentFailure):
    pass


class ResumeStateCorrupt(AgentFailure):
    pass


class SecretInTrace(AgentFailure):
    pass


class MissingDecisionRecord(AgentFailure):
    """A tool step was stored without the decision that selected it."""


class WriteBeforeApproval(AgentFailure):
    pass


class WriteAlreadyApproved(AgentFailure):
    """approve_write was called for a write that is already approved. The model can execute it."""


class DuplicateProposal(AgentFailure):
    """A propose tool repeated an open write. The model can approve or execute the existing one."""


class StepAlreadyDone(AgentFailure):
    """The tool's step is already complete. The model can call the next incomplete step."""


class TraceFileMissing(AgentFailure):
    """The audit command was given a path that is not a file."""


class TraceMalformed(AgentFailure):
    """A trace file is not a JSON object with a steps list."""


class EffectivenessUnconfirmed(AgentFailure):
    """Verification was requested out of order. The model can read the next tool and continue."""


class CloseBeforeVerification(EffectivenessUnconfirmed):
    """Close was requested before every change was verified. The model can continue."""


class SkipIntake(AgentFailure):
    """A tool ran before intake. The model can call record_intake and continue."""


class WrongCaseType(AgentFailure):
    pass


class WrongEscalationType(AgentFailure):
    pass


class PolicyGate(AgentFailure):
    """A workflow rule rejected the tool. The model can read it and choose another tool."""


class RepeatedGateLoop(AgentFailure):
    """The same tool hit the same gate on three consecutive model turns."""


class ObligationsOpen(AgentFailure):
    """Close was requested while a handoff or the customer-update write is still open."""


class CaseIncomplete(AgentFailure):
    """complete_run was called before the practice case finished. The model can continue."""


class PostCloseCallIgnored(AgentFailure):
    """A call arrived after the case closed. The run ends; the call is not executed."""


# Stops the run. PolicyGate and UnknownTool are written on the trace and the loop continues.
HARD_STOPS = (
    FoundryKeyMissing,
    FoundryAuthFailed,
    FoundryRateLimited,
    FoundryServerBusy,
    FoundryRequestRejected,
    EmptyCompletion,
    ModelNoToolCall,
    StepBudgetExceeded,
    CostBudgetExceeded,
    ResumeStateCorrupt,
    SecretInTrace,
    MissingDecisionRecord,
    WriteBeforeApproval,
    WrongCaseType,
    WrongEscalationType,
    RepeatedGateLoop,
)
