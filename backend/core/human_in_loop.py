"""
JARVIS OMEGA - Human-in-the-Loop
Interrupt mechanism, approval workflows, and human feedback integration
"""

import asyncio
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Optional, Callable, Awaitable, Union
from collections import defaultdict


class InterruptType(str, Enum):
    """Types of interrupts"""
    APPROVAL = "approval"           # Need human approval to proceed
    INPUT = "input"                 # Need human input
    CONFIRMATION = "confirmation"   # Need yes/no confirmation
    CHOICE = "choice"               # Need choice from options
    REVIEW = "review"               # Need human review of output
    CORRECTION = "correction"       # Need human to correct something


class InterruptStatus(str, Enum):
    """Interrupt status"""
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    MODIFIED = "modified"
    TIMEOUT = "timeout"
    CANCELLED = "cancelled"


@dataclass
class Interrupt:
    """Human interrupt request"""
    id: str
    type: InterruptType
    message: str
    context: dict = field(default_factory=dict)
    options: list[str] = field(default_factory=list)  # For CHOICE type
    default: Any = None
    timeout: float = 300.0  # 5 minutes default
    status: InterruptStatus = InterruptStatus.PENDING
    response: Any = None
    created_at: float = field(default_factory=time.time)
    resolved_at: Optional[float] = None
    metadata: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "type": self.type.value,
            "message": self.message,
            "context": self.context,
            "options": self.options,
            "default": self.default,
            "timeout": self.timeout,
            "status": self.status.value,
            "response": self.response,
            "created_at": self.created_at,
            "resolved_at": self.resolved_at,
            "metadata": self.metadata,
        }


@dataclass
class ApprovalRequest:
    """Approval request for sensitive operations"""
    id: str
    operation: str
    description: str
    risk_level: str = "medium"  # low, medium, high, critical
    details: dict = field(default_factory=dict)
    required_approvers: int = 1
    approvers: list[str] = field(default_factory=list)
    status: InterruptStatus = InterruptStatus.PENDING
    created_at: float = field(default_factory=time.time)
    resolved_at: Optional[float] = None


class HumanInLoop:
    """
    Human-in-the-loop coordinator.
    Manages interrupts, approvals, and human feedback for agent workflows.
    """

    def __init__(self):
        self._interrupts: dict[str, Interrupt] = {}
        self._approvals: dict[str, ApprovalRequest] = {}
        self._pending_by_thread: dict[str, list[str]] = defaultdict(list)
        self._response_handlers: dict[str, asyncio.Future] = {}
        self._notification_handlers: list[Callable[[Interrupt], Awaitable[None]]] = []
        self._approval_policies: dict[str, dict] = {}

    def interrupt(
        self,
        thread_id: str,
        type: InterruptType,
        message: str,
        context: dict = None,
        options: list[str] = None,
        default: Any = None,
        timeout: float = 300.0,
    ) -> Interrupt:
        """Create an interrupt request"""
        interrupt = Interrupt(
            id=str(uuid.uuid4())[:12],
            type=type,
            message=message,
            context=context or {},
            options=options or [],
            default=default,
            timeout=timeout,
        )
        interrupt.context["thread_id"] = thread_id

        self._interrupts[interrupt.id] = interrupt
        self._pending_by_thread[thread_id].append(interrupt.id)

        # Create future for response
        self._response_handlers[interrupt.id] = asyncio.get_event_loop().create_future()

        # Notify handlers
        for handler in self._notification_handlers:
            asyncio.create_task(handler(interrupt))

        return interrupt

    async def wait_for_response(self, interrupt_id: str) -> Any:
        """Wait for human response to interrupt"""
        future = self._response_handlers.get(interrupt_id)
        if not future:
            raise ValueError(f"Interrupt not found: {interrupt_id}")

        interrupt = self._interrupts[interrupt_id]

        try:
            response = await asyncio.wait_for(future, timeout=interrupt.timeout)
            return response
        except asyncio.TimeoutError:
            interrupt.status = InterruptStatus.TIMEOUT
            interrupt.resolved_at = time.time()
            self._response_handlers.pop(interrupt.id, None)
            thread_id = interrupt.context.get("thread_id")
            if thread_id and interrupt.id in self._pending_by_thread[thread_id]:
                self._pending_by_thread[thread_id].remove(interrupt.id)
            # Approvals and confirmations MUST fail closed on timeout (never trust truthy default)
            if interrupt.type in (InterruptType.APPROVAL, InterruptType.CONFIRMATION):
                return False
            return interrupt.default

    def respond(self, interrupt_id: str, response: Any) -> bool:
        """Respond to an interrupt"""
        interrupt = self._interrupts.get(interrupt_id)
        if not interrupt:
            return False

        if interrupt.status != InterruptStatus.PENDING:
            return False

        interrupt.status = InterruptStatus.APPROVED
        interrupt.response = response
        interrupt.resolved_at = time.time()

        # Resolve future
        future = self._response_handlers.pop(interrupt_id, None)
        if future and not future.done():
            future.set_result(response)

        # Clean up
        thread_id = interrupt.context.get("thread_id")
        if thread_id and interrupt_id in self._pending_by_thread[thread_id]:
            self._pending_by_thread[thread_id].remove(interrupt_id)

        return True

    def reject(self, interrupt_id: str, reason: str = "") -> bool:
        """Reject a pending interrupt"""
        interrupt = self._interrupts.get(interrupt_id)
        if not interrupt or interrupt.status != InterruptStatus.PENDING:
            return False

        interrupt.status = InterruptStatus.REJECTED
        interrupt.response = {"rejected": True, "reason": reason}
        interrupt.resolved_at = time.time()

        future = self._response_handlers.pop(interrupt_id, None)
        if future and not future.done():
            future.set_exception(ValueError(f"Rejected: {reason}"))

        thread_id = interrupt.context.get("thread_id")
        if thread_id and interrupt_id in self._pending_by_thread[thread_id]:
            self._pending_by_thread[thread_id].remove(interrupt_id)

        return True

    def modify(self, interrupt_id: str, modified_response: Any) -> bool:
        """Modify a pending interrupt response"""
        interrupt = self._interrupts.get(interrupt_id)
        if not interrupt or interrupt.status != InterruptStatus.PENDING:
            return False

        interrupt.status = InterruptStatus.MODIFIED
        interrupt.response = modified_response
        interrupt.resolved_at = time.time()

        future = self._response_handlers.pop(interrupt_id, None)
        if future and not future.done():
            future.set_result(modified_response)

        thread_id = interrupt.context.get("thread_id")
        if thread_id and interrupt_id in self._pending_by_thread[thread_id]:
            self._pending_by_thread[thread_id].remove(interrupt_id)

        return True

    def get_interrupt(self, interrupt_id: str) -> Optional[Interrupt]:
        return self._interrupts.get(interrupt_id)

    def get_pending_interrupts(self, thread_id: str) -> list[Interrupt]:
        """Get pending interrupts for a thread"""
        interrupt_ids = self._pending_by_thread.get(thread_id, [])
        return [self._interrupts[iid] for iid in interrupt_ids if iid in self._interrupts]

    def on_notification(self, handler: Callable[[Interrupt], Awaitable[None]]):
        """Register notification handler"""
        self._notification_handlers.append(handler)

    # Approval workflows

    def request_approval(
        self,
        thread_id: str,
        operation: str,
        description: str,
        risk_level: str = "medium",
        details: dict = None,
        required_approvers: int = 1,
    ) -> ApprovalRequest:
        """Request approval for sensitive operation"""
        approval = ApprovalRequest(
            id=str(uuid.uuid4())[:12],
            operation=operation,
            description=description,
            risk_level=risk_level,
            details=details or {},
            required_approvers=required_approvers,
        )

        self._approvals[approval.id] = approval

        # Create interrupt for approval
        self.interrupt(
            thread_id=thread_id,
            type=InterruptType.APPROVAL,
            message=f"Approval required: {description}",
            context={"approval_id": approval.id, "operation": operation},
            options=["Approve", "Reject"],
            default="Reject",
            timeout=3600.0,  # 1 hour for approvals
        )

        return approval

    def approve(self, approval_id: str, approver: str, approved: bool = True) -> bool:
        """Record strict boolean approval or denial decision."""
        if type(approved) is not bool:
            raise ValueError("Approval decision must be a strict boolean")
        approval = self._approvals.get(approval_id)
        if not approval or approval.status != InterruptStatus.PENDING:
            return False

        if not approved:
            return self.reject_approval(approval_id, approver, reason="Denied by user")

        if approver not in approval.approvers:
            approval.approvers.append(approver)

        if len(approval.approvers) >= approval.required_approvers:
            approval.status = InterruptStatus.APPROVED
            approval.resolved_at = time.time()

            # Resolve associated interrupt
            for interrupt in self._interrupts.values():
                if interrupt.context.get("approval_id") == approval_id:
                    self.respond(interrupt.id, {"approved": True, "approvers": approval.approvers})
                    break

        return True

    def reject_approval(self, approval_id: str, approver: str, reason: str = "") -> bool:
        """Record rejection only if the approval is currently pending."""
        approval = self._approvals.get(approval_id)
        if not approval or approval.status != InterruptStatus.PENDING:
            return False

        approval.status = InterruptStatus.REJECTED
        approval.resolved_at = time.time()

        # Resolve associated interrupt
        for interrupt in self._interrupts.values():
            if interrupt.context.get("approval_id") == approval_id:
                self.reject(interrupt.id, reason)
                break

        return True

    def get_approval(self, approval_id: str) -> Optional[ApprovalRequest]:
        return self._approvals.get(approval_id)

    def get_pending_approvals(self) -> list[ApprovalRequest]:
        return [a for a in self._approvals.values() if a.status == InterruptStatus.PENDING]

    # Approval policies

    def set_approval_policy(self, operation: str, policy: dict):
        """Set approval policy for operation"""
        self._approval_policies[operation] = policy

    def check_approval_required(self, operation: str, context: dict = None) -> bool:
        """Check if operation requires approval"""
        policy = self._approval_policies.get(operation)
        if not policy:
            return False

        # Check conditions
        if "condition" in policy:
            # Evaluate condition (simplified)
            return True

        return True

    def get_required_approvers(self, operation: str) -> int:
        policy = self._approval_policies.get(operation, {})
        return policy.get("required_approvers", 1)

    def get_risk_level(self, operation: str) -> str:
        policy = self._approval_policies.get(operation, {})
        return policy.get("risk_level", "medium")


# Default approval policies
DEFAULT_POLICIES = {
    "delete_file": {"risk_level": "high", "required_approvers": 1},
    "delete_repo": {"risk_level": "critical", "required_approvers": 2},
    "merge_pr": {"risk_level": "medium", "required_approvers": 1},
    "deploy_production": {"risk_level": "critical", "required_approvers": 2},
    "run_shell_command": {"risk_level": "high", "required_approvers": 1},
    "modify_config": {"risk_level": "medium", "required_approvers": 1},
    "send_notification": {"risk_level": "low", "required_approvers": 1},
    "create_user": {"risk_level": "high", "required_approvers": 1},
    "grant_permission": {"risk_level": "critical", "required_approvers": 2},
}


# Global human-in-loop instance
_human_in_loop: Optional[HumanInLoop] = None


def get_human_in_loop() -> HumanInLoop:
    """Get or create global human-in-loop coordinator"""
    global _human_in_loop
    if _human_in_loop is None:
        _human_in_loop = HumanInLoop()
        # Set default policies
        for op, policy in DEFAULT_POLICIES.items():
            _human_in_loop.set_approval_policy(op, policy)
    return _human_in_loop


# Convenience functions for common interrupt types

async def request_approval(
    thread_id: str,
    operation: str,
    description: str,
    risk_level: str = "medium",
    details: dict = None,
) -> Any:
    """Request approval and wait for response"""
    hil = get_human_in_loop()
    approval = hil.request_approval(thread_id, operation, description, risk_level, details)
    return await hil.wait_for_response(
        next(iid for iid, i in hil._interrupts.items() if i.context.get("approval_id") == approval.id)
    )


async def request_input(
    thread_id: str,
    message: str,
    default: Any = None,
    timeout: float = 300.0,
) -> Any:
    """Request text input from human"""
    hil = get_human_in_loop()
    interrupt = hil.interrupt(thread_id, InterruptType.INPUT, message, default=default, timeout=timeout)
    return await hil.wait_for_response(interrupt.id)


async def request_confirmation(
    thread_id: str,
    message: str,
    default: bool = False,
    timeout: float = 300.0,
) -> bool:
    """Request yes/no confirmation"""
    hil = get_human_in_loop()
    interrupt = hil.interrupt(
        thread_id, InterruptType.CONFIRMATION, message,
        options=["Yes", "No"], default="Yes" if default else "No", timeout=timeout
    )
    response = await hil.wait_for_response(interrupt.id)
    return response == "Yes"


async def request_choice(
    thread_id: str,
    message: str,
    options: list[str],
    default: str = None,
    timeout: float = 300.0,
) -> str:
    """Request choice from options"""
    hil = get_human_in_loop()
    interrupt = hil.interrupt(
        thread_id, InterruptType.CHOICE, message,
        options=options, default=default, timeout=timeout
    )
    return await hil.wait_for_response(interrupt.id)


async def request_review(
    thread_id: str,
    message: str,
    content: Any,
    timeout: float = 600.0,
) -> Any:
    """Request human review of content"""
    hil = get_human_in_loop()
    interrupt = hil.interrupt(
        thread_id, InterruptType.REVIEW, message,
        context={"content": content}, timeout=timeout
    )
    return await hil.wait_for_response(interrupt.id)