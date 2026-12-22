/** Hand-picked aliases onto the generated schema, for readability at call sites. */
import type { components } from "./schema";

type S = components["schemas"];

export type UserOut = S["UserOut"];
export type Role = UserOut["role"];
export type OrgOut = S["OrgOut"];
export type MemberRole = OrgOut["role"];
export type MemberOut = S["MemberOut"];

export type ServerOut = S["ServerOut"];
export type ServerStatus = ServerOut["status"];
export type InstallCommand = S["InstallCommand"];

export type ConnectionOut = S["ConnectionOut"];
export type SourceOut = S["SourceOut"];
export type DestinationOut = S["DestinationOut"];
export type DestinationKind = DestinationOut["kind"];
export type KeyOut = S["KeyOut"];
export type RecoveryKeyOut = S["RecoveryKeyOut"];
export type PolicyOut = S["PolicyOut"];

export type JobOut = S["JobOut"];
export type ReadinessOut = S["ReadinessOut"];
export type ReadinessLevel = ReadinessOut["level"];
export type Schedule = S["Schedule"];

export type RunOut = S["RunOut"];
export type RunDetail = S["RunDetail"];
export type RunStatus = RunOut["status"];
export type ArtifactOut = S["ArtifactOut"];
export type EntriesOut = S["EntriesOut"];

export type RestoreOut = S["RestoreOut"];
export type RestoreStatus = RestoreOut["status"];
export type RecoveryTestOut = S["RecoveryTestOut"];
export type TestStatus = RecoveryTestOut["status"];

export type ChannelOut = S["ChannelOut"];
export type NotificationEventOut = S["EventOut"];

export type OverviewOut = S["OverviewOut"];
export type AuditEntryOut = S["AuditEntryOut"];
export type MetaOut = S["MetaOut"];
export type SystemOut = S["SystemOut"];
