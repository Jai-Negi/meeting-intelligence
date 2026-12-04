import Link from "next/link";
import type { ComponentProps, ReactNode } from "react";

type Variant = "lemon" | "petrol" | "quiet";

const BASE =
  "press inline-flex min-h-12 items-center justify-center gap-2 whitespace-nowrap rounded-[4px] px-5 text-base font-semibold leading-none transition-[transform,background-color] duration-[120ms] ease-snap active:scale-[0.97] disabled:cursor-not-allowed disabled:opacity-60";

const VARIANTS: Record<Variant, string> = {
  lemon: "bg-lemon text-ink hover:bg-[#ffee7e]",
  petrol: "bg-petrol text-on-petrol hover:bg-petrol-deep",
  quiet: "border border-line bg-surface text-ink hover:bg-sunk",
};

type CommonProps = { variant?: Variant; className?: string; children: ReactNode };

type LinkProps = CommonProps & { href: string } & Omit<ComponentProps<typeof Link>, "href" | "className" | "children">;
type ButtonProps = CommonProps & { href?: undefined } & Omit<ComponentProps<"button">, "className" | "children">;

/** A link when it has an href, a real button otherwise. 48px high. */
export function Button(props: LinkProps | ButtonProps) {
  const { variant = "petrol", className = "", children, ...rest } = props;
  const classes = `${BASE} ${VARIANTS[variant]} ${className}`;
  if (props.href !== undefined) {
    const { href, ...linkRest } = rest as Omit<LinkProps, keyof CommonProps>;
    return (
      <Link href={href} className={classes} {...linkRest}>
        {children}
      </Link>
    );
  }
  return (
    <button type="button" className={classes} {...(rest as Omit<ButtonProps, keyof CommonProps>)}>
      {children}
    </button>
  );
}
