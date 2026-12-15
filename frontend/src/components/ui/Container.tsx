import type { HTMLAttributes } from 'react'
import { cn } from '../../lib/utils'

export interface ContainerProps extends HTMLAttributes<HTMLDivElement> {
  size?: 'narrow' | 'standard' | 'wide'
}

const sizes = {
  narrow: 'max-w-3xl',
  standard: 'max-w-6xl',
  wide: 'max-w-7xl',
}

export function Container({ size = 'standard', className, ...props }: ContainerProps) {
  return <div {...props} className={cn('mx-auto w-full px-4 sm:px-6 lg:px-8', sizes[size], className)} />
}
