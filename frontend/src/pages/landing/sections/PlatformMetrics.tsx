import { AnimatedCounter } from '@/components/landing/AnimatedCounter'
import { Stagger } from '@/components/motion/Stagger'

const METRICS = [
  {
    value: 99.9,
    suffix: '%',
    label: 'Hallucination Reduction',
    description: 'Measured against baseline LLM outputs using our proprietary Reflection Engine.'
  },
  {
    value: 10,
    suffix: 'x',
    label: 'Faster Retrieval',
    description: 'Our hybrid sparse-dense indices return context in milliseconds.'
  },
  {
    value: 100,
    suffix: 'M+',
    label: 'Documents Indexed',
    description: 'Scales effortlessly from small startups to Fortune 500 enterprises.'
  },
  {
    value: 0,
    label: 'Data Leaks',
    description: 'SOC2 Type II compliant with strict RBAC boundary enforcement.'
  }
]

export function PlatformMetrics() {
  return (
    <section className="pt-20 pb-8 lg:pt-24 lg:pb-10 relative z-10">
      <div className="container mx-auto px-4 md:px-8 max-w-7xl">
        <Stagger className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-12 lg:gap-8 divide-y md:divide-y-0 md:divide-x divide-white/15" staggerDelay={0.1}>
          {METRICS.map((metric) => (
            <div
              key={metric.label}
              className="flex flex-col items-center text-center pt-8 md:pt-0 px-4 group"
            >
              <div className="text-4xl md:text-5xl font-bold text-slate-50 mb-4 drop-shadow-[0_2px_10px_rgba(2,10,14,0.65)]">
                <AnimatedCounter
                  value={metric.value}
                  suffix={metric.suffix}
                  decimals={metric.value % 1 !== 0 ? 1 : 0}
                  className="text-teal-300 group-hover:text-emerald-200 transition-colors"
                />
              </div>
              <h3 className="text-lg font-semibold text-slate-50 mb-2 drop-shadow-[0_1px_6px_rgba(2,10,14,0.75)]">
                {metric.label}
              </h3>
              <p className="text-sm text-slate-200/95 leading-relaxed drop-shadow-[0_1px_5px_rgba(2,10,14,0.8)]">
                {metric.description}
              </p>
            </div>
          ))}
        </Stagger>
      </div>
    </section>
  )
}
