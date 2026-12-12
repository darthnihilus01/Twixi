export interface GoogleScopeSpec {
  scope: string;
  label: string;
  accessLevel: "Profile" | "Read" | "Write / Send";
  purpose: string;
  trigger: string;
}

export const SITE_CONFIG = {
  appName: "Twixi",
  tagline: "Personal desktop AI companion for Fedora and GNOME Wayland",
  domain: "twixi.deeeznuts.me",
  homeUrl: "https://twixi.deeeznuts.me/",
  privacyUrl: "https://twixi.deeeznuts.me/privacy",
  termsUrl: "https://twixi.deeeznuts.me/terms",
  supportUrl: "https://twixi.deeeznuts.me/support",
  supportEmail: "support@deeeznuts.me",
  privacyEmail: "privacy@deeeznuts.me",
  effectiveDate: "December 12, 2026",
  googlePermissionsUrl: "https://myaccount.google.com/permissions",
} as const;

export const GOOGLE_SCOPES: GoogleScopeSpec[] = [
  {
    scope: "openid · auth/userinfo.email · auth/userinfo.profile",
    label: "Google Identity & Email",
    accessLevel: "Profile",
    purpose:
      "Identifies which Google account is linked to your Twixi Account Hub and displays your account label.",
    trigger: "Runs once during Google OAuth sign-in.",
  },
  {
    scope: "https://www.googleapis.com/auth/gmail.readonly",
    label: "Read Gmail Messages & Headers",
    accessLevel: "Read",
    purpose:
      "Summarizes unread inbox messages when you ask Twixi to triage email and verifies Gmail connectivity.",
    trigger: "Runs only when you ask to check unread mail or run an account connection test.",
  },
  {
    scope: "https://www.googleapis.com/auth/gmail.send",
    label: "Send Email via Gmail",
    accessLevel: "Write / Send",
    purpose:
      "Sends emails or active-tab links you ask Twixi to share with a saved contact (such as sending an article or video link to a friend).",
    trigger: "Runs only after a direct user command or confirmation.",
  },
  {
    scope: "https://www.googleapis.com/auth/calendar.events",
    label: "Google Calendar Events",
    accessLevel: "Write / Send",
    purpose:
      "Reads upcoming schedule context for briefings and creates or updates calendar events you explicitly request.",
    trigger: "Runs on calendar queries, schedule briefings, or explicit event commands.",
  },
  {
    scope: "https://www.googleapis.com/auth/tasks",
    label: "Google Tasks",
    accessLevel: "Write / Send",
    purpose:
      "Reads your Google Tasks lists and adds or updates follow-up tasks when you ask Twixi to track an item.",
    trigger: "Runs on task queries, account tests, or explicit task commands.",
  },
];

export const GOOGLE_LIMITED_USE_RULES = [
  "Google Workspace data is used strictly to provide and maintain the user-facing Gmail, Calendar, and Tasks capabilities you enable inside Twixi.",
  "Twixi never sells Google user data, never transfers it to data brokers, and never shares it with third parties except as required to execute your explicit request or comply with applicable law.",
  "Twixi never uses Google Workspace data for serving advertisements or retargeting.",
  "Twixi never uses Google Workspace data to train generalized AI or machine-learning models.",
  "Human access to stored Google data does not occur unless you explicitly request support assistance and grant consent, or when required for security investigation or legal compliance.",
] as const;

export const MASCOT_FRAMES = [
  { key: "idle", label: "Idle", src: "/clay-assets/frames/idle_0.png", desc: "Waiting quietly in the GNOME corner." },
  { key: "listening", label: "Listening", src: "/clay-assets/frames/listening_0.png", desc: "Capturing voice after \"hey twixi\"." },
  { key: "thinking", label: "Thinking", src: "/clay-assets/frames/thinking_0.png", desc: "Checking MemoryOS and intent routes." },
  { key: "working", label: "Working", src: "/clay-assets/frames/working_0.png", desc: "Running a safe background read or send." },
  { key: "needs_approval", label: "Needs Approval", src: "/clay-assets/frames/needs_approval_0.png", desc: "Paused for your Approve / Deny click." },
  { key: "done", label: "Done", src: "/clay-assets/frames/done_0.png", desc: "Task completed and logged locally." },
  { key: "error", label: "Error", src: "/clay-assets/frames/error_0.png", desc: "Action blocked or failed safely." },
] as const;
