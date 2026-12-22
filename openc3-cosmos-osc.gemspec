# encoding: ascii-8bit

Gem::Specification.new do |s|
  s.name = 'openc3-cosmos-osc'
  s.summary = 'Open Sound Control (OSC) for OpenC3 COSMOS'
  s.description = <<-EOF
    Sends commands as Open Sound Control (OSC) messages and reads OSC as telemetry.
  EOF
  s.licenses = ['MIT']
  s.authors = ['Clay Ito']
  s.email = ['support@openc3.com']
  s.homepage = 'https://github.com/OpenC3/openc3-cosmos-osc'
  s.platform = Gem::Platform::RUBY
  s.required_ruby_version = '>= 3.0'

  if ENV['VERSION']
    s.version = ENV['VERSION'].dup
  else
    time = Time.now.strftime("%Y%m%d%H%M%S")
    s.version = '0.0.0' + ".#{time}"
  end
  s.files = Dir.glob("{targets,public}/**/*") + %w(Rakefile README.md LICENSE.md plugin.txt)
  s.files = s.files.reject { |file| file.include?('__pycache__') }

  s.metadata = {
    "source_code_uri" => "https://github.com/OpenC3/openc3-cosmos-osc",
    "openc3_store_title" => "Open Sound Control (OSC)",
    "openc3_store_description" => "Open Sound Control (OSC) for COSMOS: drive Sonic Pi, SuperCollider, TouchOSC or any OSC app from commands and scripts, and read OSC back as telemetry.",
    "openc3_store_keywords" => "osc, open sound control, music, audio, sonification",
    "openc3_store_access_type" => "public",
    "openc3_store_image" => "public/store_img.jpg"
  }
end
