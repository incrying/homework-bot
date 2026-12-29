export type Config = {
  channel: string;
  instructors: Set<string>;
  admins: Set<string>;
};

export class ConfigError extends Error {}

const ids = (s = "") =>
  new Set(s.split(",").map((x) => x.trim()).filter(Boolean));

/** slack env set으로 넣은 값을 읽는다 */
export function readConfig(env: Record<string, string>): Config {
  const missing = ["CHANNEL_ID", "INSTRUCTOR_IDS", "ADMIN_IDS"]
    .filter((k) => !env[k]?.trim());
  if (missing.length) {
    throw new ConfigError(`설정값이 없어요: ${missing.join(", ")}`);
  }
  return {
    channel: env.CHANNEL_ID.trim(),
    instructors: ids(env.INSTRUCTOR_IDS),
    admins: ids(env.ADMIN_IDS),
  };
}
