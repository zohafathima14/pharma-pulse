import type { HTMLAttributes } from 'react';

export interface MaterialIconProps extends Omit<HTMLAttributes<HTMLSpanElement>, 'children'> {
  name: string;
  size?: number;
  filled?: boolean;
}

export function MaterialIcon({
  name,
  size = 20,
  filled = false,
  className = '',
  style,
  ...rest
}: MaterialIconProps) {
  return (
    <span
      aria-hidden="true"
      className={`material-symbols-outlined shrink-0 select-none ${className}`}
      style={{
        fontSize: `${size}px`,
        fontVariationSettings: filled ? "'FILL' 1" : "'FILL' 0",
        ...style,
      }}
      {...rest}
    >
      {name}
    </span>
  );
}
